"""The `regridiq` command: check the setup, run each step's experiments, serve the app.

Try `regridiq --help`. A command for a step that is not built yet says so and exits with 3.
"""

from __future__ import annotations

import platform
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from itertools import pairwise
from typing import Annotated

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table
from sqlalchemy.engine import make_url

from regridiq import __version__, pipelines
from regridiq.config import get_config, get_settings
from regridiq.domain import METHODS
from regridiq.steps import BUILD_STEPS, NotBuiltYet

console = Console()

app = typer.Typer(
    help="ReGridIQ: which feeders to switch on first after load shedding.",
    no_args_is_help=True,
    add_completion=False,
)
data_app = typer.Typer(help="Download and prepare the Lahore data (step 1).", no_args_is_help=True)
physics_app = typer.Typer(
    help="Check the transformer temperature model (step 2).", no_args_is_help=True
)
simulate_app = typer.Typer(
    help="Simulate outages and compare the methods (step 3).", no_args_is_help=True
)
surge_app = typer.Typer(help="Train and check the surge prediction (step 4).", no_args_is_help=True)
agent_app = typer.Typer(
    help="Ask the AI agent, and run its 40-question test (step 6).", no_args_is_help=True
)
serve_app = typer.Typer(help="Run the Streamlit app or the API.", no_args_is_help=True)

app.add_typer(data_app, name="data")
app.add_typer(physics_app, name="physics")
app.add_typer(simulate_app, name="simulate")
app.add_typer(surge_app, name="surge")
app.add_typer(agent_app, name="agent")
app.add_typer(serve_app, name="serve")


def main() -> None:
    """Entry point of the `regridiq` command."""
    try:
        app()
    except NotBuiltYet as exc:
        console.print(f"[yellow]{escape(str(exc))}[/yellow] See docs/BUILD_ORDER.md.")
        raise SystemExit(3) from None


def _shown_database(url: str) -> str:
    """The database address, with any password hidden."""
    parsed = make_url(url)
    return parsed.render_as_string(hide_password=True) if parsed.password else url


def _size(size_bytes: int | None) -> str:
    if size_bytes is None:
        return "unknown"
    return f"{size_bytes / 1e6:.1f} MB" if size_bytes >= 100_000 else f"{size_bytes / 1e3:.0f} kB"


@app.command()
def info() -> None:
    """Show versions, folders, settings and which data is downloaded."""
    from regridiq.data.download import status

    settings = get_settings()
    config = get_config()
    network = config.network
    table = Table(show_header=False, box=None)
    table.add_row("ReGridIQ", __version__)
    table.add_row("Python", platform.python_version())
    table.add_row("Project folder", str(settings.root_dir))
    table.add_row("Database", escape(_shown_database(settings.resolved_database_url)))
    table.add_row("Agent model", f"{settings.llm_model} (effort {settings.llm_effort})")
    table.add_row(
        "Station",
        f"{network.feeders.count} feeders x {network.feeders.local_transformers_per_feeder} "
        f"local transformers, {network.grid_transformer.rated_kva:,.0f} kVA, "
        f"{network.loading.mode} loading",
    )
    table.add_row(
        "Limits",
        f"{network.limits.hot_spot_c:g} °C hot spot, {network.limits.load_pu:g} x rated load",
    )
    table.add_row("Surge numbers", config.surge.source)
    for group, (have, total) in status(settings.raw_dir).items():
        table.add_row(f"Data: {group}", f"{have} of {total} files")
    console.print(table)
    console.print("\nBuild steps (docs/BUILD_ORDER.md):")
    for step, title in BUILD_STEPS.items():
        console.print(f"  {step}. {title}")


# --- Step 1 ----------------------------------------------------------------------------


@data_app.command("download")
def data_download(
    group: Annotated[
        list[str] | None,
        typer.Option(
            "--group",
            "-g",
            help="precon, weather, rewdp or outage_scripts; repeat for more. Default: precon and weather.",
        ),
    ] = None,
    force: Annotated[bool, typer.Option("--force", help="Download again even if present.")] = False,
    list_only: Annotated[bool, typer.Option("--list", help="List the files and stop.")] = False,
) -> None:
    """Download the public data into data/raw (and unpack the archives)."""
    from regridiq.data.download import fetch_all
    from regridiq.data.sources import select

    try:
        sources = select(group)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    if list_only:
        table = Table("File", "Group", "Size", "Licence")
        for source in sources:
            table.add_row(
                *(
                    escape(cell)
                    for cell in (source.key, source.group, _size(source.size_bytes), source.licence)
                )
            )
        console.print(table)
        return
    console.print(escape(f"Downloading {len(sources)} files into {get_settings().raw_dir} ..."))
    failed = 0
    for fetched in fetch_all(sources, get_settings().raw_dir, force=force):
        if fetched.error:
            failed += 1
            console.print(f"[red]failed[/red]  {escape(f'{fetched.source.key}: {fetched.error}')}")
        else:
            console.print(f"[green]ok[/green]      {escape(fetched.source.key)}")
    if failed:
        raise typer.Exit(code=1)


@data_app.command("prepare")
def data_prepare() -> None:
    """Read the downloaded homes and weather into tables (step 1)."""
    for path in pipelines.prepare_data(get_settings()):
        console.print(f"wrote {path}")


@data_app.command("surge")
def data_surge() -> None:
    """Find the outages, measure the real surge and draw the chart (step 1)."""
    report = pipelines.measure_surge(get_settings())
    console.print(
        f"{report.outages:,} home outages: gaps of 30 min to 12 h that 3 or more homes"
        " started within 15 minutes."
    )
    table = Table("Outage length", "Outages", "Peak load / normal")
    for bucket, peak in report.peaks.items():
        table.add_row(str(bucket), f"{report.counts[bucket]:,}", f"{peak:.2f} x")
    console.print(table)
    console.print(
        f"Check: on days without an outage, load / normal is {report.control:.2f}"
        " (it should be about 1)."
    )
    shapes = Table("May-Sep outages", "How many", "Peak", "Holds", "Fades over")
    for name, (count, shape) in report.shapes.items():
        if shape is None:
            shapes.add_row(name, f"{count:,}", "-", "-", "-")
        else:
            shapes.add_row(
                name,
                f"{count:,}",
                f"{shape.peak:.2f} x",
                f"{shape.hold_min} min",
                f"{shape.fade_min} min",
            )
    console.print("The plan's surge shape, fitted to May-Sep (configs/surge.yaml uses these):")
    console.print(shapes)
    console.print(
        "Checkpoint (docs/BUILD_ORDER.md): a fitted peak of about 1.5 x or more after long"
        " outages keeps loading.mode: normal in configs/network.yaml; less means busy stations."
    )
    for path in report.written:
        console.print(escape(f"wrote {path}"))


# --- Step 2 ----------------------------------------------------------------------------


@physics_app.command("check")
def physics_check() -> None:
    """Compare our thermal model with the reference library (target: within 0.1 °C)."""
    gap = pipelines.check_physics(get_settings())
    verdict = "[green]pass[/green]" if gap < 0.1 else "[red]fail[/red]"
    console.print(f"Largest difference over 20 hours: {gap:.2g} °C (target: under 0.1)  {verdict}")


# --- Step 3 ----------------------------------------------------------------------------


@simulate_app.command("tune")
def simulate_tune() -> None:
    """Tune the fixed delay, lookup table and safety margin on 1,000 outages."""
    from regridiq.simulation.tune import load_tuned

    with console.status("Tuning on 1,000 outages (a few minutes)"):
        path = pipelines.tune_methods(get_settings())
    tuned = load_tuned(path, get_config().simulation)
    console.print(f"Fixed delay: {tuned.fixed_delay_min:g} min between feeders")
    console.print(f"Planner's safety margin: {tuned.safety_margin:.0%}")
    table = Table("Outage length", *_cells(tuned.lookup.ambient_edges_c, "°C"))
    for label, row in zip(
        _cells(tuned.lookup.outage_edges_h, "h"), tuned.lookup.waits_min, strict=True
    ):
        table.add_row(label, *(f"{wait:g} min" for wait in row))
    console.print("Lookup table: the wait between feeders")
    console.print(table)
    console.print(f"wrote {path}")


@simulate_app.command("compare")
def simulate_compare() -> None:
    """Compare the four methods on 1,000 new outages."""
    with console.status("Running every method on 1,000 new outages (a few minutes)"):
        path = pipelines.compare_methods(get_settings())
    console.print(path.with_suffix(".md").read_text(encoding="utf-8"))
    console.print(f"wrote {path}")


@simulate_app.command("sensitivity")
def simulate_sensitivity() -> None:
    """Run every "when the assumptions change" case in configs/simulation.yaml."""
    with console.status("Seven cases, 1,000 outages each (several minutes)"):
        path = pipelines.run_sensitivity(get_settings())
    console.print(path.with_suffix(".md").read_text(encoding="utf-8"))
    console.print(f"wrote {path}")


@simulate_app.command("worst-case")
def simulate_worst_case() -> None:
    """The four methods with forecasts as far off as step 4 measured on small groups."""
    with console.status("Tuning the margin again and comparing (several minutes)"):
        path = pipelines.compare_worst_case(get_settings())
    console.print(path.with_suffix(".md").read_text(encoding="utf-8"))
    console.print(f"wrote {path}")


def _cells(edges: tuple[float, ...], unit: str) -> list[str]:
    """Labels for the cells between edges: under 2 h, 2-4 h, 4 h and over."""
    labels = [f"under {edges[0]:g} {unit}"]
    labels += [f"{low:g}-{high:g} {unit}" for low, high in pairwise(edges)]
    return [*labels, f"{edges[-1]:g} {unit} and over"]


@app.command()
def plan(
    outage_hours: Annotated[float, typer.Argument(help="How long the feeders were off.")],
    ambient_c: Annotated[float, typer.Argument(help="Air temperature now, °C.")],
    hour: Annotated[int, typer.Option(help="Hour supply returns, 0-23.")] = 20,
    method: Annotated[str, typer.Option(help=f"One of: {', '.join(METHODS)}.")] = "planner",
) -> None:
    """Print a restoration plan for one situation (step 3)."""
    from regridiq import services

    if method not in METHODS:
        raise typer.BadParameter(f"method must be one of {', '.join(METHODS)}")
    situation = services.make_situation(outage_hours, ambient_c, hour)
    result = services.make_plan(situation, method)  # the check above narrows it to MethodName
    table = Table("Step", "Feeder", "Switch at (min)")
    for step in result.steps:
        table.add_row(str(step.order), str(step.feeder_id), f"{step.switch_at_min:g}")
    console.print(table)
    if result.mean_customer_wait_min is None:
        console.print(f"No safe plan. Feeders left off: {', '.join(map(str, result.left_off))}")
        console.print(result.note)
    else:
        console.print(f"Average customer wait: {result.mean_customer_wait_min:.1f} min")


# --- Step 4 ----------------------------------------------------------------------------


@surge_app.command("train")
def surge_train() -> None:
    """Train LightGBM on earlier months and compare it with the average on later ones."""
    with console.status("Reading the shared outages and training (about a minute)"):
        report = pipelines.train_surge_model(get_settings())
    table = Table("Model", "Mean absolute error of the peak", "Test outages")
    for row in report.comparison.itertuples():
        table.add_row(str(row.model), f"{row.mae:.3f}", f"{row.events:,}")
    console.print(
        f"Trained on {report.train_events:,} shared outages before {report.test_from}, "
        "tested on the later ones:"
    )
    console.print(table)
    lead = report.lead
    console.print(
        f"How sure: LightGBM is better in {lead.share_won:.0%} of 10,000 resamples of the test "
        f"outages; 90% of its leads fall between {lead.low:.3f} and {lead.high:.3f}."
    )
    console.print(
        "Bias (mean forecast minus measured peak): "
        + ", ".join(f"{model} {value:+.3f}" for model, value in report.bias.items())
    )
    console.print(
        "Forecast error, as a share of the surge's excess: "
        f"{report.small_group_error:.0%} on the test outages (3 to 19 homes each), "
        f"{report.feeder_error:.0%} left at feeder size. configs/simulation.yaml takes them "
        "as worst_case_prediction_error and prediction_error."
    )
    for path in report.written:
        console.print(f"wrote {path}")


# --- Step 6 ----------------------------------------------------------------------------


@agent_app.command("ask")
def agent_ask(
    question: Annotated[str, typer.Argument(help="Your question, in English or Urdu.")],
) -> None:
    """Ask the AI agent one question."""
    from regridiq.agent.graph import ask

    with _reaching_claude():
        reply = ask(question)
    console.print(escape(reply.text))
    console.print(f"[dim]tools used: {', '.join(reply.tools_called) or 'none'}[/dim]")


@agent_app.command("eval")
def agent_eval() -> None:
    """Run the 40 test questions (target: right tool in 36 or more, no invented numbers).

    Every question calls Claude, so a run costs money. With REGRIDIQ_LLM_BASE_URL set to a
    local model server, it is free but slow.
    """
    with _reaching_claude():
        console.print(f"wrote {pipelines.evaluate_agent(get_settings())}")


@contextmanager
def _reaching_claude() -> Iterator[None]:
    """Turn "no credentials" or "no network" into a message saying what to do."""
    import anthropic

    from regridiq.agent.graph import CLAUDE_SIGN_IN

    try:
        yield
    except anthropic.AnthropicError as error:
        server = get_settings().llm_base_url
        if server:
            console.print(
                f"[red]Could not reach the model server at {escape(server)}:[/red] "
                f"{escape(str(error))}"
            )
            console.print(
                "Start it first (for Ollama: `ollama serve`), or leave REGRIDIQ_LLM_BASE_URL "
                "empty to use Claude."
            )
        else:
            console.print(f"[red]Could not reach Claude:[/red] {escape(str(error))}")
            console.print(CLAUDE_SIGN_IN)
        raise typer.Exit(code=1) from None


# --- Serving ---------------------------------------------------------------------------


@serve_app.command("app")
def serve_streamlit(port: Annotated[int, typer.Option(help="Port to listen on.")] = 8501) -> None:
    """Run the Streamlit app."""
    script = get_settings().root_dir / "app" / "streamlit_app.py"
    command = [sys.executable, "-m", "streamlit", "run", str(script), "--server.port", str(port)]
    raise typer.Exit(code=subprocess.call(command))


@serve_app.command("api")
def serve_api(
    host: Annotated[str, typer.Option(help="Address to listen on.")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Port to listen on.")] = 8000,
    reload: Annotated[bool, typer.Option("--reload", help="Restart on code changes.")] = False,
) -> None:
    """Run the FastAPI backend."""
    import uvicorn

    uvicorn.run("regridiq.api.main:app", host=host, port=port, reload=reload)
