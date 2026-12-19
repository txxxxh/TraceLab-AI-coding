import json
import os
from pathlib import Path
import click
from .config import load, resolve_variables
from .graph import plan
from .manifest import safe_path, validate
from .runner import run as execute


@click.group()
@click.option("--workspace", type=click.Path(path_type=Path), required=True)
@click.option("--manifest", "manifest_path", default="workflow.json")
@click.option("--profile", default=None)
@click.option("--set", "overrides", multiple=True)
@click.pass_context
def cli(ctx, workspace, manifest_path, profile, overrides):
    # TODO: validate configuration and translate domain errors to ClickException.
    manifest = load(safe_path(workspace, manifest_path))
    variables = resolve_variables(manifest, profile, os.environ, overrides)
    ctx.obj = (workspace, manifest, variables)


@cli.command("plan")
@click.argument("targets", nargs=-1, required=True)
@click.pass_obj
def plan_command(state, targets):
    workspace, manifest, _ = state
    click.echo(json.dumps(plan(validate(manifest, workspace)["tasks"], targets)))


@cli.command("run")
@click.argument("targets", nargs=-1, required=True)
@click.pass_obj
def run_command(state, targets):
    workspace, manifest, variables = state
    click.echo(json.dumps(execute(workspace, manifest, targets, variables)))


if __name__ == "__main__":
    cli()
