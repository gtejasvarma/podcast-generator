"""Command-line interface for podcast-generator."""

from __future__ import annotations

import asyncio
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

from podcast_generator.config import AppConfig, load_config
from podcast_generator.delivery.audio import format_itunes_duration
from podcast_generator.delivery.server import serve_podcast_directory
from podcast_generator.pipeline import PodcastPipeline
from podcast_generator.sources.json_file import JsonFileBookmarkSource
from podcast_generator.sources.twitter_oauth import TwitterOAuthClient
from podcast_generator.storage.remote_state import S3StateSync
from podcast_generator.storage.state import StateStore

console = Console(soft_wrap=True)


def _is_ci() -> bool:
    return os.getenv("GITHUB_ACTIONS") == "true" or os.getenv("CI") == "true"


def _display_url(url: str | None, feed_token: str) -> str:
    """Format a feed or audio URL for console output, redacting private feed URLs in CI."""
    if not url:
        return ""
    if _is_ci():
        return "<redacted in CI>"
    return url


def _display_s3_uri(uri: str) -> str:
    """Redact bucket names from s3:// URIs in CI logs."""
    if _is_ci() and uri.startswith("s3://"):
        parts = uri[5:].split("/", 1)
        suffix = f"/{parts[1]}" if len(parts) > 1 else ""
        return f"s3://<redacted>{suffix}"
    return uri


def _load(ctx: click.Context) -> AppConfig:
    return load_config(config_path=ctx.obj.get("config"), env_file=ctx.obj.get("env"))


@click.group()
@click.option(
    "--config",
    "config_path",
    type=click.Path(dir_okay=False),
    default=None,
    help="Path to config.yaml (defaults to ./config.yaml if present).",
)
@click.option(
    "--env-file",
    "env_file",
    type=click.Path(dir_okay=False),
    default=None,
    help="Path to .env file (defaults to ./.env).",
)
@click.pass_context
def cli(ctx: click.Context, config_path: str | None, env_file: str | None) -> None:
    """Turn your Twitter/X bookmarks into a daily commute podcast via NotebookLM."""
    ctx.ensure_object(dict)
    ctx.obj["config"] = config_path
    ctx.obj["env"] = env_file


@cli.command("init")
@click.option("--force", is_flag=True, help="Overwrite existing config.yaml or .env.")
def init_cmd(force: bool) -> None:
    """Scaffold config.yaml and .env with a fresh secret RSS feed token."""
    repo_root = Path.cwd()
    example_cfg = repo_root / "config.example.yaml"
    example_env = repo_root / ".env.example"
    target_cfg = repo_root / "config.yaml"
    target_env = repo_root / ".env"

    if example_cfg.exists() and (force or not target_cfg.exists()):
        shutil.copy2(example_cfg, target_cfg)
        console.print(f"[green]Created[/green] {target_cfg}")
    elif target_cfg.exists():
        console.print(f"[yellow]Exists[/yellow]  {target_cfg} (use --force to overwrite)")

    if example_env.exists() and (force or not target_env.exists()):
        token = secrets.token_urlsafe(24)
        content = example_env.read_text(encoding="utf-8").replace(
            "change-me-to-a-random-secret-token", token
        )
        target_env.write_text(content, encoding="utf-8")
        console.print(
            f"[green]Created[/green] {target_env} with generated private PODCAST_FEED_TOKEN"
        )
    elif target_env.exists():
        console.print(f"[yellow]Exists[/yellow]  {target_env} (use --force to overwrite)")

    console.print(
        "\nNext steps:\n"
        "  1. Add [bold]X_CLIENT_ID[/bold] (and [bold]X_CLIENT_SECRET[/bold] if confidential) to .env\n"
        "  2. Run [bold]podcast-gen auth twitter[/bold]\n"
        "  3. Run [bold]podcast-gen auth notebooklm[/bold]\n"
        "  4. Run [bold]podcast-gen run[/bold]"
    )


@cli.group("auth")
def auth_group() -> None:
    """Authenticate with X (Twitter) API v2 and NotebookLM."""


@auth_group.command("twitter")
@click.option("--no-browser", is_flag=True, help="Print the auth URL without opening a browser.")
@click.pass_context
def auth_twitter(ctx: click.Context, no_browser: bool) -> None:
    """Run OAuth 2.0 PKCE login for X Bookmarks API."""
    cfg = _load(ctx)
    cfg.ensure_dirs()
    store = StateStore(cfg.db_path)
    oauth = TwitterOAuthClient(cfg.twitter, store)

    token = asyncio.run(oauth.login_interactive(open_browser=not no_browser))
    who = f"@{token.username} (id={token.user_id})" if token.username else f"id={token.user_id}"
    console.print(f"[green]Authenticated with X as {who}.[/green]")


@auth_group.command("notebooklm")
@click.option(
    "--master-token",
    is_flag=True,
    help="Mint a durable master_token.json for unattended GitHub Actions / CI runs.",
)
@click.option(
    "--account",
    default=None,
    help="Google account email (used with --master-token).",
)
@click.option(
    "--browser",
    type=click.Choice(["chromium", "chrome", "msedge"]),
    default=None,
    help="Browser to use for interactive login (try 'chrome' on macOS if Chromium crashes).",
)
@click.option(
    "--browser-cookies",
    default=None,
    help="Optional browser name (e.g. chrome, firefox) for headless cookie import.",
)
@click.option("--check", is_flag=True, help="Check existing NotebookLM authentication status.")
def auth_notebooklm(
    master_token: bool,
    account: str | None,
    browser: str | None,
    browser_cookies: str | None,
    check: bool,
) -> None:
    """Authenticate NotebookLM via notebooklm-py (`notebooklm login` / `auth check`)."""
    sibling = Path(sys.executable).parent / "notebooklm"
    notebooklm_bin = str(sibling) if sibling.exists() else (shutil.which("notebooklm") or "notebooklm")

    if check:
        cmd = [notebooklm_bin, "auth", "check", "--test"]
    elif master_token:
        cmd = [notebooklm_bin, "login", "--master-token"]
        if account:
            cmd.extend(["--account", account])
        if browser:
            cmd.extend(["--browser", browser])
    elif browser_cookies:
        cmd = [notebooklm_bin, "login", "--browser-cookies", browser_cookies]
    else:
        cmd = [notebooklm_bin, "login"]
        if browser:
            cmd.extend(["--browser", browser])

    console.print(f"Running: [bold]{' '.join(cmd)}[/bold]")
    result = subprocess.run(cmd, check=False)
    if result.returncode != 0:
        raise click.ClickException(
            f"NotebookLM command failed (exit {result.returncode}). "
            "If browser login is required, install browser extras: "
            "uv pip install -e '.[browser]' && playwright install chromium"
        )


@cli.command("sync")
@click.option(
    "--source-file",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    default=None,
    help="Import bookmarks from a local JSON file instead of calling X API v2.",
)
@click.option("--max-items", type=int, default=None, help="Max new bookmarks to fetch.")
@click.pass_context
def sync_cmd(ctx: click.Context, source_file: Path | None, max_items: int | None) -> None:
    """Fetch new Twitter/X bookmarks and store them in SQLite."""
    cfg = _load(ctx)
    pipeline = PodcastPipeline(cfg)
    source = JsonFileBookmarkSource(source_file) if source_file else None
    result = asyncio.run(pipeline.sync_bookmarks(source=source, max_items=max_items))
    console.print(
        f"[green]Sync complete:[/green] fetched={result.fetched}, "
        f"new={result.inserted}, already_seen={result.skipped_existing}"
    )


@cli.command("generate")
@click.option("--title", default=None, help="Custom episode title.")
@click.option("--max-bookmarks", type=int, default=None, help="Max pending bookmarks to include.")
@click.option("--min-bookmarks", type=int, default=None, help="Min pending bookmarks required.")
@click.option("--skip-enrichment", is_flag=True, help="Skip fetching linked article bodies.")
@click.option("--no-plan", is_flag=True, help="Disable theme clustering/splitting; build a single flat episode.")
@click.option("--dry-run", is_flag=True, help="Compile digest Markdown without generating audio.")
@click.option(
    "--with-planner",
    is_flag=True,
    help="With --dry-run, run the live NotebookLM theme planner to inspect themes, thinkers, and formats.",
)
@click.pass_context
def generate_cmd(
    ctx: click.Context,
    title: str | None,
    max_bookmarks: int | None,
    min_bookmarks: int | None,
    skip_enrichment: bool,
    no_plan: bool,
    dry_run: bool,
    with_planner: bool,
) -> None:
    """Compile pending bookmarks into themed digests and generate podcast episode(s) via NotebookLM."""
    cfg = _load(ctx)
    pipeline = PodcastPipeline(cfg)
    digests, episodes, _, _, reason, errors = asyncio.run(
        pipeline.generate_episodes(
            title=title,
            max_bookmarks=max_bookmarks,
            min_bookmarks=min_bookmarks,
            skip_enrichment=skip_enrichment,
            dry_run=dry_run,
            use_planner=False if no_plan else None,
            plan_in_dry_run=with_planner,
        )
    )
    if not episodes:
        console.print(f"[yellow]{reason}[/yellow]")
        for digest in digests:
            fmt = f" ({digest.audio_format}/{digest.audio_length})" if digest.audio_format else ""
            console.print(
                f"  Digest{fmt}: {digest.title} -> {cfg.digests_dir / f'{digest.episode_id}.md'}"
            )
        return

    digests_by_id = {d.episode_id: d for d in digests}
    for ep in episodes:
        d = digests_by_id.get(ep.id)
        fmt_info = f" ({d.audio_format}/{d.audio_length})" if d and d.audio_format else ""
        console.print(
            f"[green]Episode generated:[/green] {ep.title}{fmt_info}\n"
            f"  Audio: {ep.audio_local_path} ({format_itunes_duration(ep.duration_seconds)})\n"
            f"  Bookmarks included: {len(ep.bookmark_ids)}"
        )
    for err in errors:
        console.print(f"[yellow]Warning:[/yellow] {err}")


@cli.command("publish")
@click.pass_context
def publish_cmd(ctx: click.Context) -> None:
    """Build and publish the private RSS feed (feed.xml + episodes)."""
    cfg = _load(ctx)
    pipeline = PodcastPipeline(cfg)
    feed_url = pipeline.publish_feed()
    console.print(
        f"[green]Published private RSS feed:[/green] "
        f"{_display_url(feed_url, cfg.podcast.feed_token)}"
    )


@cli.command("run")
@click.option(
    "--source-file",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    default=None,
    help="Use a local JSON file instead of calling X API v2.",
)
@click.option("--title", default=None, help="Custom episode title.")
@click.option("--max-sync", type=int, default=None, help="Max new bookmarks to fetch.")
@click.option("--max-bookmarks", type=int, default=None, help="Max pending bookmarks to process.")
@click.option("--min-bookmarks", type=int, default=None, help="Min bookmarks required.")
@click.option("--skip-sync", is_flag=True, help="Skip fetching new bookmarks; use pending queue.")
@click.option("--skip-enrichment", is_flag=True, help="Skip fetching linked article bodies.")
@click.option("--no-plan", is_flag=True, help="Disable theme clustering/splitting; build a single flat episode.")
@click.option("--dry-run", is_flag=True, help="Sync & compile digest(s) without generating audio.")
@click.option(
    "--with-planner",
    is_flag=True,
    help="With --dry-run, run the live NotebookLM theme planner to inspect themes, thinkers, and formats.",
)
@click.option(
    "--sync-state",
    is_flag=True,
    help="Pull state.db from S3_STATE_BUCKET before running and push back afterwards (for CI).",
)
@click.pass_context
def run_cmd(
    ctx: click.Context,
    source_file: Path | None,
    title: str | None,
    max_sync: int | None,
    max_bookmarks: int | None,
    min_bookmarks: int | None,
    skip_sync: bool,
    skip_enrichment: bool,
    no_plan: bool,
    dry_run: bool,
    with_planner: bool,
    sync_state: bool,
) -> None:
    """Run the full pipeline: Sync -> Enrich -> Plan Themes -> Generate (NotebookLM) -> Publish RSS."""
    cfg = _load(ctx)
    state_sync = S3StateSync(cfg) if sync_state else None
    if state_sync is not None:
        existed = state_sync.pull()
        state_uri = _display_s3_uri(
            f"s3://{cfg.publisher.s3_state_bucket}/{state_sync.state_key}"
        )
        if existed:
            console.print(f"[cyan]Pulled state.db[/cyan] from {state_uri}")
        else:
            console.print("[yellow]No remote state.db found yet; starting fresh.[/yellow]")

    try:
        pipeline = PodcastPipeline(cfg)
        source = JsonFileBookmarkSource(source_file) if source_file else None
        result = asyncio.run(
            pipeline.run(
                source=source,
                title=title,
                max_sync=max_sync,
                max_bookmarks=max_bookmarks,
                min_bookmarks=min_bookmarks,
                skip_sync=skip_sync,
                skip_enrichment=skip_enrichment,
                dry_run=dry_run,
                use_planner=False if no_plan else None,
                plan_in_dry_run=with_planner,
            )
        )
    finally:
        # Always push state.db back if pulled, so rotated X refresh tokens are never lost on partial failures
        if state_sync is not None and cfg.db_path.exists():
            dest = state_sync.push()
            console.print(f"[cyan]Pushed state.db[/cyan] to {_display_s3_uri(dest)}")

    if result.sync:
        console.print(
            f"[cyan]Synced:[/cyan] fetched={result.sync.fetched}, "
            f"new={result.sync.inserted}, existing={result.sync.skipped_existing}"
        )
    if not result.episodes:
        console.print(f"[yellow]{result.skipped_reason}[/yellow]")
        for digest in result.digests:
            fmt = f" ({digest.audio_format}/{digest.audio_length})" if digest.audio_format else ""
            console.print(
                f"  Digest{fmt}: {digest.title} -> {cfg.digests_dir / f'{digest.episode_id}.md'}"
            )
        return

    digests_by_id = {d.episode_id: d for d in result.digests}
    console.print(f"[green]Published {len(result.episodes)} episode(s)![/green]")
    for idx, ep in enumerate(result.episodes, start=1):
        d = digests_by_id.get(ep.id)
        fmt_info = f" ({d.audio_format}/{d.audio_length})" if d and d.audio_format else ""
        themes_str = (
            ", ".join(t.name for t in d.themes)
            if d and d.themes
            else ""
        )
        lines = [
            f"  {idx}. {ep.title}{fmt_info}",
            f"     Duration:  {format_itunes_duration(ep.duration_seconds)} ({len(ep.bookmark_ids)} bookmarks)",
        ]
        if themes_str:
            lines.append(f"     Themes:    {themes_str}")
        lines.append(f"     Audio:     {_display_url(ep.audio_url, cfg.podcast.feed_token)}")
        console.print("\n".join(lines))

    console.print(f"  RSS Feed: {_display_url(result.feed_url, cfg.podcast.feed_token)}")
    for err in result.errors:
        console.print(f"[yellow]Warning:[/yellow] {err}")


@cli.group("state")
def state_group() -> None:
    """Sync local state.db with your private S3/R2 state bucket (for GitHub Actions)."""


@state_group.command("pull")
@click.pass_context
def state_pull(ctx: click.Context) -> None:
    """Download state.db from S3_STATE_BUCKET."""
    cfg = _load(ctx)
    syncer = S3StateSync(cfg)
    state_uri = _display_s3_uri(
        f"s3://{cfg.publisher.s3_state_bucket}/{syncer.state_key}"
    )
    if syncer.pull():
        console.print(f"[green]Pulled[/green] {state_uri} -> {cfg.db_path}")
    else:
        console.print(f"[yellow]Not found:[/yellow] {state_uri}")


@state_group.command("push")
@click.pass_context
def state_push(ctx: click.Context) -> None:
    """Upload local state.db snapshot to S3_STATE_BUCKET."""
    cfg = _load(ctx)
    syncer = S3StateSync(cfg)
    dest = syncer.push()
    console.print(f"[green]Pushed[/green] {cfg.db_path} -> {_display_s3_uri(dest)}")


@cli.command("serve")
@click.option("--host", default="127.0.0.1", show_default=True, help="Bind host.")
@click.option("--port", default=8080, show_default=True, type=int, help="Bind port.")
@click.pass_context
def serve_cmd(ctx: click.Context, host: str, port: int) -> None:
    """Serve the generated private RSS feed and audio files over HTTP (with Range support)."""
    cfg = _load(ctx)
    server = serve_podcast_directory(cfg.output_dir, host=host, port=port)
    feed_path = f"/{cfg.feed_relative_dir}/feed.xml"
    index_path = f"/{cfg.feed_relative_dir}/index.html"
    console.print(
        f"[green]Serving podcast feed at[/green] http://{host}:{port}{feed_path}\n"
        f"[green]Companion web player:[/green]    http://{host}:{port}{index_path}\n"
        "Press Ctrl+C to stop."
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        console.print("\nStopping server.")
    finally:
        server.server_close()


@cli.command("status")
@click.pass_context
def status_cmd(ctx: click.Context) -> None:
    """Show queue counts, auth status, and published episodes."""
    cfg = _load(ctx)
    cfg.ensure_dirs()
    store = StateStore(cfg.db_path)

    counts = store.get_bookmark_counts()
    token = store.get_token("twitter")
    episodes = store.list_episodes()

    console.print(f"[bold]Database:[/bold] {cfg.db_path}")
    console.print(
        f"[bold]Feed URL:[/bold] {_display_url(cfg.feed_url, cfg.podcast.feed_token)}"
    )
    if token:
        exp = "expired (will auto-refresh)" if token.is_expired() else "valid"
        who = f"@{token.username}" if token.username else (token.user_id or "authenticated")
        console.print(f"[bold]X Auth:[/bold]   {who} ({exp})")
    else:
        console.print("[bold]X Auth:[/bold]   [yellow]Not configured[/yellow]")

    console.print(
        f"[bold]Bookmarks:[/bold] pending={counts.get('pending', 0)}, "
        f"included={counts.get('included', 0)}, "
        f"skipped={counts.get('skipped', 0)}, "
        f"archived={counts.get('archived', 0)}"
    )

    if episodes:
        table = Table(title="Published Episodes")
        table.add_column("ID", style="cyan")
        table.add_column("Title")
        table.add_column("Duration", justify="right")
        table.add_column("Bookmarks", justify="right")
        table.add_column("Published")
        for ep in episodes:
            table.add_row(
                ep.id,
                ep.title,
                format_itunes_duration(ep.duration_seconds) if ep.duration_seconds else "—",
                str(len(ep.bookmark_ids)),
                ep.published_at.strftime("%Y-%m-%d %H:%M"),
            )
        console.print(table)
    else:
        console.print("[dim]No episodes generated yet.[/dim]")
