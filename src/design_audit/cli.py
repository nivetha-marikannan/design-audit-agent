"""Command-line interface — the demo surface.

    design-audit analyze screenshot.png
    design-audit analyze screenshot.png --out reports/ --json-logs
    design-audit benchmark benchmark/
"""

from __future__ import annotations

import sys
from pathlib import Path

# Force UTF-8 on legacy Windows consoles (cp1252) so box-drawing and symbols in
# the rich output don't raise UnicodeEncodeError. Safe no-op elsewhere.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    except Exception:
        pass

import typer
from rich.console import Console
from rich.table import Table

from .agent import DesignAuditAgent
from .config import ConfigError, load_config
from .image_loader import ImageLoadError
from .logging_setup import get_logger
from .models.base import ModelError
from .monitoring import RegressionMonitor
from .monitoring.baseline_store import slugify_source as _slug
from .regression_agent import RegressionAuditAgent
from .report import (
    monitor_to_json,
    regression_to_json,
    sort_findings,
    to_json,
    write_json,
    write_markdown,
    write_monitor_json,
    write_monitor_markdown,
    write_regression_json,
    write_regression_markdown,
)
from .schema import (
    AuditReport,
    ChangeDirection,
    MonitorRun,
    MonitorStatus,
    RegressionReport,
    Severity,
)

app = typer.Typer(add_completion=False, help="Autonomous UI/UX design-audit agent.")
console = Console()

_DIRECTION_STYLE = {
    ChangeDirection.REGRESSION: "bold red",
    ChangeDirection.IMPROVEMENT: "bold green",
    ChangeDirection.NEUTRAL: "dim",
}

_SEVERITY_STYLE = {
    Severity.CRITICAL: "bold white on red",
    Severity.HIGH: "bold red",
    Severity.MEDIUM: "yellow",
    Severity.LOW: "cyan",
    Severity.INFO: "dim",
}


def _render(report: AuditReport) -> None:
    console.rule(f"[bold]Design Audit — {Path(report.image.path).name}")
    console.print(f"[dim]{report.image.width}×{report.image.height} "
                  f"{report.image.format} · model: {report.model_used}[/dim]")
    console.print(f"\n{report.summary}\n")

    if report.findings:
        table = Table(show_lines=True)
        table.add_column("#", width=2)
        table.add_column("Sev", width=8)
        table.add_column("Principle", width=16)
        table.add_column("Finding", max_width=46, overflow="fold")
        table.add_column("Conf", width=5)
        table.add_column("Verified", width=14)
        for i, f in enumerate(sort_findings(report.findings), start=1):
            style = _SEVERITY_STYLE[f.severity]
            measured = ""
            if f.measured and "contrast_ratio" in f.measured:
                measured = f" [dim]({f.measured['contrast_ratio']}:1)[/dim]"
            table.add_row(
                str(i),
                f"[{style}]{f.severity.value}[/{style}]",
                f.principle.value,
                f"[bold]{f.title}[/bold]\n[dim]{f.location}[/dim]{measured}",
                f"{f.confidence}%",
                f.verification.value,
            )
        console.print(table)
        console.print("[dim]Full recommendations are in the JSON/Markdown report.[/dim]")

    if report.rejected:
        console.print("\n[bold]Rejected during verification "
                      "(anti-hallucination):[/bold]")
        for r in report.rejected:
            console.print(f"  [dim]x {r.title} - {r.reason}[/dim]")

    if report.annotated_image_path:
        console.print(f"\n[green]Annotated image:[/green] "
                      f"{report.annotated_image_path}")


@app.command()
def analyze(
    image: str = typer.Argument(..., help="Path to a PNG/JPG/WebP screenshot."),
    out: str = typer.Option(None, "--out", "-o",
                            help="Directory to write JSON, Markdown, and annotated PNG."),
    provider: str = typer.Option(None, "--provider",
                                 help="Override provider: claude | openai."),
    json_only: bool = typer.Option(False, "--json", help="Print only JSON to stdout."),
    json_logs: bool = typer.Option(False, "--json-logs",
                                   help="Emit structured JSON logs to stderr."),
) -> None:
    """Audit a single screenshot for design & accessibility issues."""
    logger = get_logger(json_logs=json_logs)
    try:
        config = load_config()
        if provider:
            object.__setattr__(config, "provider", provider.lower())

        out_dir = Path(out) if out else None
        annotated_target = (out_dir / f"{Path(image).stem}.annotated.png"
                            if out_dir else None)

        agent = DesignAuditAgent.from_config(config, logger=logger)
        report = agent.audit(image, annotate_to=annotated_target)

        # Persist artifacts FIRST so a console rendering glitch can never lose them.
        jp = mp = None
        if out_dir:
            stem = Path(image).stem
            jp = write_json(report, out_dir / f"{stem}.report.json")
            mp = write_markdown(report, out_dir / f"{stem}.report.md")

        if json_only:
            console.print_json(to_json(report))
        else:
            _render(report)
            if jp and mp:
                console.print(f"[green]Wrote[/green] {jp}\n[green]Wrote[/green] {mp}")

    except (ConfigError, ImageLoadError, ModelError) as exc:
        # Fail clearly: a known, actionable error, not a stack trace dump.
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=2)
    except Exception as exc:  # truly unexpected — still surface, don't hide
        console.print(f"[bold red]Unexpected error:[/bold red] {exc}")
        raise typer.Exit(code=1)


def _render_regression(report: RegressionReport) -> None:
    console.rule(f"[bold]Before/After Regression — "
                 f"{Path(report.baseline.path).name} -> "
                 f"{Path(report.current.path).name}")
    pct = (f" · {report.pixel_diff_percent}% pixels changed"
           if report.pixel_diff_percent is not None else "")
    console.print(f"[dim]model: {report.model_used}{pct}[/dim]\n")

    v = report.verdict
    net_style = _DIRECTION_STYLE[v.net]
    console.print(f"Overall verdict: [{net_style}]{v.net.value.upper()}[/{net_style}]")
    console.print(f"[dim]{v.summary}[/dim]\n")

    if report.findings:
        table = Table(show_lines=True)
        table.add_column("#", width=2)
        table.add_column("Direction", width=12)
        table.add_column("Sev", width=8)
        table.add_column("Change", max_width=44, overflow="fold")
        table.add_column("Conf", width=5)
        table.add_column("Verified", width=14)
        for i, f in enumerate(report.findings, start=1):
            style = _DIRECTION_STYLE[f.direction]
            dirlabel = f.direction.value + ("\n(a11y)" if f.is_accessibility_regression else "")
            measured = ""
            if f.measured and "contrast_after" in f.measured:
                measured = (f" [dim]({f.measured['contrast_before']}:1 -> "
                            f"{f.measured['contrast_after']}:1)[/dim]")
            table.add_row(
                str(i),
                f"[{style}]{dirlabel}[/{style}]",
                f.severity.value,
                f"[bold]{f.title}[/bold]\n[dim]{f.location}[/dim]{measured}",
                f"{f.confidence}%",
                f.verification.value,
            )
        console.print(table)
        console.print("[dim]Full reasoning is in the JSON/Markdown report.[/dim]")

    if report.rejected:
        console.print("\n[bold]Rejected during verification (anti-hallucination):[/bold]")
        for r in report.rejected:
            console.print(f"  [dim]x {r.title} - {r.reason}[/dim]")

    if report.annotated_image_path:
        console.print(f"\n[green]Annotated image:[/green] {report.annotated_image_path}")


@app.command()
def compare(
    baseline: str = typer.Argument(..., help="Baseline (before) screenshot."),
    current: str = typer.Argument(..., help="Current (after) screenshot."),
    out: str = typer.Option(None, "--out", "-o",
                            help="Directory for JSON, Markdown, and annotated PNG."),
    provider: str = typer.Option(None, "--provider"),
    json_only: bool = typer.Option(False, "--json", help="Print only JSON."),
    json_logs: bool = typer.Option(False, "--json-logs", help="Structured logs."),
) -> None:
    """Compare two screenshots and classify each change (Level 2)."""
    logger = get_logger(json_logs=json_logs)
    try:
        config = load_config()
        if provider:
            object.__setattr__(config, "provider", provider.lower())

        out_dir = Path(out) if out else None
        annotated_target = (out_dir / f"{Path(current).stem}.diff.png"
                            if out_dir else None)

        agent = RegressionAuditAgent.from_config(config, logger=logger)
        report = agent.compare(baseline, current, annotate_to=annotated_target)

        jp = mp = None
        if out_dir:
            stem = Path(current).stem
            jp = write_regression_json(report, out_dir / f"{stem}.regression.json")
            mp = write_regression_markdown(report, out_dir / f"{stem}.regression.md")

        if json_only:
            console.print_json(regression_to_json(report))
        else:
            _render_regression(report)
            if jp and mp:
                console.print(f"[green]Wrote[/green] {jp}\n[green]Wrote[/green] {mp}")

    except (ConfigError, ImageLoadError, ModelError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=2)
    except Exception as exc:
        console.print(f"[bold red]Unexpected error:[/bold red] {exc}")
        raise typer.Exit(code=1)


_STATUS_STYLE = {
    MonitorStatus.REGRESSION_DETECTED: "bold white on red",
    MonitorStatus.PASS: "bold green",
    MonitorStatus.BASELINE_ESTABLISHED: "bold cyan",
    MonitorStatus.ERROR: "bold yellow",
}


def _render_monitor(run: MonitorRun) -> None:
    console.rule("[bold]Autonomous Monitoring Run (Level 3)")
    headline = ("[bold white on red] REGRESSION(S) DETECTED [/]"
                if run.has_regression else "[bold green]ALL CLEAR[/bold green]")
    console.print(f"{headline}   [dim]model: {run.model_used} · "
                  f"store: {run.store_path}[/dim]\n")

    table = Table(show_lines=True)
    table.add_column("Page", max_width=24, overflow="fold")
    table.add_column("Status", width=22)
    table.add_column("Baseline", width=8)
    table.add_column("Masked", width=7)
    table.add_column("Result", max_width=52, overflow="fold")
    for r in run.results:
        style = _STATUS_STYLE[r.status]
        bv = f"v{r.baseline_version}" if r.baseline_version is not None else "-"
        masked = str(len(r.masked_regions)) if r.masked_regions else "-"
        table.add_row(
            f"[bold]{r.page_id}[/bold]\n[dim]{r.capture_backend}[/dim]",
            f"[{style}] {r.status.value} [/{style}]",
            bv, masked,
            r.message,
        )
    console.print(table)

    # Surface the measured regressions + the anti-hallucination rejections.
    for r in run.results:
        if r.regression is None:
            continue
        regs = [f for f in r.regression.findings
                if f.direction is ChangeDirection.REGRESSION]
        if regs:
            console.print(f"\n[bold]{r.page_id}[/bold] regressions:")
            for f in regs:
                meas = ""
                if f.measured and "contrast_after" in (f.measured or {}):
                    meas = (f" [dim]({f.measured['contrast_before']}:1 -> "
                            f"{f.measured['contrast_after']}:1)[/dim]")
                a11y = " [red](a11y)[/red]" if f.is_accessibility_regression else ""
                console.print(f"  [red]x[/red] {f.title}{a11y}{meas} "
                              f"[dim]({f.verification.value})[/dim]")
        if r.regression.rejected:
            console.print(f"  [dim]anti-hallucination — rejected "
                          f"{len(r.regression.rejected)} unverifiable diff(s)[/dim]")


@app.command()
def monitor(
    source: str = typer.Argument(...,
        help="A live URL (browser capture) or a path to a rendered screenshot."),
    page_id: str = typer.Option(None, "--page-id",
        help="Stable id for the baseline; derived from the source if omitted."),
    store: str = typer.Option("reports/baselines", "--store",
        help="Directory holding versioned baselines."),
    out: str = typer.Option(None, "--out", "-o",
        help="Directory to write the monitoring JSON + Markdown report."),
    watchlist: str = typer.Option(None, "--watchlist",
        help="JSON file of pages to check; SOURCE is ignored if given."),
    probe: str = typer.Option(None, "--probe",
        help="A second same-state screenshot to auto-detect volatile regions "
             "(static backend)."),
    no_auto_mask: bool = typer.Option(False, "--no-auto-mask",
        help="Disable automatic volatile-region detection."),
    update_baseline: bool = typer.Option(False, "--update-baseline",
        help="Promote the current capture to baseline when the check PASSES."),
    establish: bool = typer.Option(False, "--establish-baseline",
        help="Force (re)establish the baseline from the current capture and stop."),
    static: bool = typer.Option(False, "--static",
        help="Force the offline static capture backend."),
    provider: str = typer.Option(None, "--provider"),
    json_only: bool = typer.Option(False, "--json", help="Print only JSON."),
    json_logs: bool = typer.Option(False, "--json-logs", help="Structured logs."),
) -> None:
    """Autonomously capture a page, compare it to its baseline, and flag
    regressions (Level 3). First run establishes the baseline."""
    logger = get_logger(json_logs=json_logs)
    try:
        config = load_config()
        if provider:
            object.__setattr__(config, "provider", provider.lower())

        mon = RegressionMonitor.from_config(config, store_path=store, logger=logger)
        prefer = "static" if static else None

        if establish:
            # Wipe any prior baseline so the next capture becomes v1 cleanly.
            pid = page_id or _slug(source)
            import shutil
            bdir = Path(store) / pid
            if bdir.exists():
                shutil.rmtree(bdir)

        if watchlist:
            run = mon.run_watchlist(
                watchlist, capture_prefer=prefer, auto_mask=not no_auto_mask,
                update_baseline=update_baseline)
        else:
            result = mon.check(
                source, page_id=page_id, capture_prefer=prefer,
                volatility_probe=probe, auto_mask=not no_auto_mask,
                update_baseline=update_baseline)
            run = MonitorRun(results=[result], store_path=store,
                             model_used=mon.agent.model.name,
                             generated_at=result.captured_at)

        jp = mp = None
        if out:
            out_dir = Path(out)
            jp = write_monitor_json(run, out_dir / "monitor.report.json")
            mp = write_monitor_markdown(run, out_dir / "monitor.report.md")

        if json_only:
            console.print_json(monitor_to_json(run))
        else:
            _render_monitor(run)
            if jp and mp:
                console.print(f"\n[green]Wrote[/green] {jp}\n[green]Wrote[/green] {mp}")

        # Exit non-zero on a detected regression so CI can gate on it.
        if run.has_regression:
            raise typer.Exit(code=3)

    except (ConfigError, ImageLoadError, ModelError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=2)


@app.command()
def benchmark(
    directory: str = typer.Argument(..., help="Folder with images + labels.json."),
    provider: str = typer.Option(None, "--provider"),
) -> None:
    """Measure precision/recall against a labeled gold set (see benchmark/README)."""
    from .benchmark import run_benchmark

    logger = get_logger()
    try:
        config = load_config()
        if provider:
            object.__setattr__(config, "provider", provider.lower())
        agent = DesignAuditAgent.from_config(config, logger=logger)
        result = run_benchmark(agent, directory)
        console.print_json(data=result)
    except (ConfigError, ModelError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=2)


def main() -> None:  # console-script friendly
    app()


if __name__ == "__main__":
    main()
