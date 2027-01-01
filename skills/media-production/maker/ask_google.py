"""Google's own `colab` command with one change: the id of a request for a machine comes from the machine's name.

Google keeps a machine under the id of the request for it. The command makes up a new id each time and forgets it when it is cut off, and
then nobody can tell whether Google gave a machine, or whose a nameless one is. With the id from the name, `granted` can ask exactly that.
This runs in the Python that Google's command was installed with (google-colab-cli 0.8.1), never in ours.
"""
import sys
import types
import uuid
from typing import Optional

import typer
from colab_cli.cli import app
from colab_cli.client import Assignment
from colab_cli.commands import session
from colab_cli.common import state

SPACE = uuid.UUID('6f1f3a52-5f0c-4c39-9b1e-0d7f6f2f4a11')


def request_id(name):
    return uuid.uuid5(SPACE, name)


@app.command(hidden=True)
def granted(name: str = typer.Option(..., '-s'), gpu: Optional[str] = typer.Option(None), high_mem: bool = typer.Option(False, '--high-mem')):
    """Print the address of the machine Google gave for this name, or none. Asks for no machine, and writes a lost record of one again."""
    variant, accelerator, shape = session.resolve_runtime_options(gpu, high_mem=high_mem)
    found = state.client._get_assignment(request_id(name), variant, accelerator, shape)
    if not isinstance(found, Assignment):
        print('granted: none')
        return
    state.client.assign = lambda *_, **__: found
    session.new(session=name, gpu=gpu, high_mem=high_mem)  # writes down what it writes for a new machine
    print(f'granted: {found.endpoint}')


if __name__ == '__main__':
    name = sys.argv[sys.argv.index('-s') + 1]
    session.uuid = types.SimpleNamespace(uuid4=lambda: request_id(name))
    app()
