"""scripts/backup.sh and scripts/restore.sh, with a docker that only pretends. local/server_check.py runs them on a real server.

A copy is good when it was read back, and only a good one takes the place of an older one.
"""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import tarfile
import time
from datetime import timedelta
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
A_COPY = r"\d{4}-\d\d-\d\dT\d{6}Z"

# What the script asks Docker for, by a part of it. `$1` of the last ones is what comes in. A good dump ends in END
DOCKER = """#!/bin/sh
echo "$*" >> {here}/asked
case "$*" in *"$BREAKS"*) [ "$BREAKS" ] && { [ "$HALF" ] && printf 'half'; echo "No such container" >&2; exit 1; } ;; esac
case "$*" in
  *pg_tables*) echo "${TABLES:-0}" ;;
  *"FROM pg_database"*) printf 'larkspire_db\\nwow_pos\\n' ;;
  *pg_dumpall*) printf 'CREATE ROLE app_user;\\nALTER ROLE postgres WITH SUPERUSER;\\nCREATE ROLE "larkspire_user";\\n-- PostgreSQL database cluster dump complete\\n' ;;
  *"pg_dump "*) for last; do :; done; echo "a dump of $last"; [ "$SLOW" ] && touch {here}/dumping && sleep 1; [ "$SHORT" ] || echo END ;;
  *"pg_restore -l"*) grep -q "a dump of ${EMPTY:-none of them}" || echo '1; 0 2 TABLE DATA public alembic_version postgres' ;;
  *pg_restore*) tail -n 1 | grep -q END || exit 1 ;;
  "volume ls -q") printf 'other_uploads\\ngenerated_larkspire_uploads\\ngenerated_elsewhere_uploads\\n' ;;
  *".last-copy'"*|*"> /app/uploads/.last-copy"*) echo now > {here}/told ;;
  *" -xzf - "*|*" -xzf -") cat > {here}/unpacked ;;
  *" -czf - "*) [ "$SHORT_FILES" ] && printf 'no archive' || tar -C {here}/files -czf - . ;;
  *"--entrypoint find "*) printf "${FILES_THERE:-}" ;;
  *"generated_larkspire_uploads:/there"*) printf "${FILES_OF_A_CLIENT:-}" ;;
esac
"""


@pytest.fixture
def server(tmp_path):
    """The repository of a server, with the scripts, a file that somebody sent and a good copy of forty days ago."""
    for name in ("repository/scripts", "files/disputes", "copies/2026-01-01T030000Z", "bin"):
        (tmp_path / name).mkdir(parents=True)
    for name in ("backup.sh", "restore.sh"):
        shutil.copy(SCRIPTS / name, tmp_path / "repository" / "scripts" / name)
    (tmp_path / "files" / "disputes" / "proof.png").write_text("a picture")
    old = tmp_path / "copies" / "2026-01-01T030000Z"
    (old / "wow_pos.dump").write_text("the old one\nEND\n")
    long_ago = time.time() - timedelta(days=40).total_seconds()
    os.utime(old, (long_ago, long_ago))
    (tmp_path / "bin" / "docker").write_text(DOCKER.replace("{here}", str(tmp_path)))
    (tmp_path / "bin" / "docker").chmod(0o755)
    return tmp_path


def _start(server: Path, script: str = "backup.sh", *said: str, **values: str) -> subprocess.Popen:
    names = ("BREAKS", "HALF", "SHORT", "SHORT_FILES", "EMPTY", "SLOW", "TABLES", "FILES_THERE", "FILES_OF_A_CLIENT")
    return subprocess.Popen(
        ["sh", str(server / "repository" / "scripts" / script), *said], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        stdin=subprocess.DEVNULL, cwd="/", env={
            **os.environ, **dict.fromkeys(names, ""), "BACKUP_DIR": str(server / "copies"), **values, "PATH": f"{server / 'bin'}:{os.environ['PATH']}",
        },
    )


def _run(*said, **values) -> subprocess.CompletedProcess:
    started = _start(*said, **values)
    out, errors = started.communicate()
    return subprocess.CompletedProcess(started.args, started.returncode, out, errors)


def _copies(server: Path) -> list[str]:
    return sorted(path.name for path in (server / "copies").iterdir())


def test_a_good_copy_has_every_database_and_every_file(server):
    done = _run(server)

    assert done.returncode == 0, done.stderr
    name, = _copies(server)  # the one of forty days ago is not needed any more
    assert re.fullmatch(A_COPY, name) and name in done.stdout
    copy = server / "copies" / name
    assert {path.name for path in copy.iterdir()} == {
        "wow_pos.dump", "larkspire_db.dump", "users.sql", "uploads.tar.gz", "generated_larkspire_uploads.tar.gz",
    }
    assert (copy / "wow_pos.dump").read_text() == "a dump of wow_pos\nEND\n"
    with tarfile.open(copy / "uploads.tar.gz") as files:
        assert files.extractfile("./disputes/proof.png").read() == b"a picture"
    # The users of the copies for clients. Ours are made with the .env of the server
    assert re.findall(r"ROLE \S+", (copy / "users.sql").read_text()) == ['ROLE "larkspire_user";']
    assert (server / "told").exists()  # the monitoring knows when it was


def test_a_copy_is_only_for_its_owner(server):
    assert _run(server).returncode == 0

    copy, = (server / "copies").iterdir()
    modes = {path.name: oct(path.stat().st_mode)[-3:] for path in (server / "copies", copy, *copy.iterdir())}
    assert modes.pop("copies") == modes.pop(copy.name) == "700" and {*modes.values()} == {"600"}


@pytest.mark.parametrize("fault", [
    {"BREAKS": "exec"}, {"BREAKS": "pg_dump "}, {"BREAKS": "pg_dump ", "HALF": "yes"}, {"BREAKS": "larkspire_db"}, {"SHORT": "yes"},
    {"EMPTY": "wow_pos"}, {"BREAKS": "-czf"}, {"BREAKS": "-czf", "HALF": "yes"}, {"SHORT_FILES": "yes"}, {"BREAKS": "pg_dumpall"},
], ids=[
    "the database is stopped", "it cannot be read", "it stopped in the middle", "the one of a copy for a client", "a dump without its end",
    "a database without tables", "the files cannot be read", "half of the files", "files that nobody can open", "the users",
])
def test_a_bad_copy_is_no_copy_and_deletes_none(fault, server):
    done = _run(server, **fault)

    assert done.returncode != 0
    assert "NOT made" in done.stderr and "Copied" not in done.stdout
    assert _copies(server) == ["2026-01-01T030000Z"]
    assert not (server / "told").exists()


def test_a_client_without_tables_yet_stops_no_copy(server):
    """The script that makes a client can stop between its database and its tables. The gold of the app is copied all the same."""
    done = _run(server, EMPTY="larkspire_db")

    assert done.returncode == 0 and "larkspire_db has no tables yet" in done.stderr
    name, = _copies(server)
    assert (server / "copies" / name / "larkspire_db.dump").exists()


def test_the_files_of_a_client_of_another_server_are_not_read(server):
    """Docker lists the volumes of the whole machine: only the ones whose database is here are of this one."""
    assert _run(server).returncode == 0

    assert "generated_larkspire_uploads:" in (server / "asked").read_text()
    assert "elsewhere" not in (server / "asked").read_text()


@pytest.mark.parametrize("cut", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP], ids=lambda one: one.name)
def test_a_copy_that_is_cut_leaves_nothing(cut, server):
    """Half of it has everything of everybody too."""
    started = _start(server, SLOW="yes")
    while not (server / "dumping").exists():
        assert started.poll() is None, started.communicate()
        time.sleep(0.05)
    started.send_signal(cut)
    _, errors = started.communicate(timeout=20)

    assert started.returncode != 0 and "NOT made" in errors
    assert _copies(server) == ["2026-01-01T030000Z"]


def test_what_was_left_when_the_server_went_off_goes_with_the_next_one(server):
    for name, hours in ((".new.aB3dE5", 30), (".new.zZ9yY8", 1)):  # another one could be at work now
        (server / "copies" / name).mkdir()
        (server / "copies" / name / "wow_pos.dump").write_text("half")
        long_ago = time.time() - timedelta(hours=hours).total_seconds()
        os.utime(server / "copies" / name, (long_ago, long_ago))

    assert _run(server).returncode == 0
    assert [name for name in _copies(server) if name.startswith(".")] == [".new.zZ9yY8"]


def test_the_copies_of_the_last_days_stay(server):
    for name in ("2026-12-01T030000Z", "notes"):
        (server / "copies" / name).mkdir()
    long_ago = time.time() - timedelta(days=90).total_seconds()
    os.utime(server / "copies" / "notes", (long_ago, long_ago))  # it is not a copy: somebody left it there

    assert _run(server, BACKUP_DAYS="50").returncode == 0
    assert [name for name in _copies(server) if not re.fullmatch(A_COPY, name)] == ["notes"]
    assert {"2026-01-01T030000Z", "2026-12-01T030000Z"} <= {*_copies(server)}


def test_no_copy_is_made_inside_the_repository(server):
    """What is there can be published with it."""
    done = _run(server, BACKUP_DIR=str(server / "repository" / "backups"))

    assert done.returncode != 0 and "inside the repository" in done.stderr
    assert not (server / "asked").exists()


# ------------------------------------------------------------------------------- bring it back


@pytest.fixture
def copy(server) -> str:
    assert _run(server, BACKUP_DAYS="50").returncode == 0
    (server / "asked").unlink()
    return str(next(path for path in (server / "copies").iterdir() if path.name != "2026-01-01T030000Z"))


def _changes(server: Path) -> list[str]:
    return [line for line in (server / "asked").read_text().splitlines() if re.search(r"pg_restore .*-d|createdb|-xzf|psql .*-f", line)]


def test_a_copy_comes_back_whole_into_an_empty_place(copy, server):
    done = _run(server, "restore.sh", copy)

    assert done.returncode == 0, done.stderr
    changes = " | ".join(_changes(server))
    for part in ("-d wow_pos", "createdb -U postgres larkspire_db", "-d larkspire_db", "generated_larkspire_uploads:/to", "-C /app/uploads -xzf -"):
        assert part in changes, changes
    assert "--exit-on-error --single-transaction" in changes  # all of a database, or nothing


@pytest.mark.parametrize("there, why", [
    ({"TABLES": "71"}, "has a database already"), ({"FILES_THERE": "/app/uploads/disputes/a.png"}, "has files already"),
    ({"FILES_OF_A_CLIENT": "/there/disputes/a.png"}, "generated_larkspire_uploads has files already"), ({"BREAKS": "/there"}, "No such container"),
], ids=["tables", "files", "files of a client", "nobody knows"])
def test_it_never_writes_over_what_there_is(there, why, copy, server):
    done = _run(server, "restore.sh", copy, **there)

    assert done.returncode != 0 and why in done.stderr
    assert _changes(server) == []


@pytest.mark.parametrize("breaks", ["wow_pos.dump", "larkspire_db.dump", "uploads.tar.gz"])
def test_nothing_is_written_from_a_copy_that_cannot_be_read(breaks, copy, server):
    (Path(copy) / breaks).write_text("half")

    done = _run(server, "restore.sh", copy)

    assert done.returncode != 0 and "NOT brought back" in done.stderr
    assert _changes(server) == []


@pytest.mark.parametrize("said", [[], ["/nowhere"], ["/tmp"]], ids=["nothing", "a folder that is not there", "one that is no copy"])
def test_it_asks_for_a_copy(said, server):
    done = _run(server, "restore.sh", *said)

    assert done.returncode != 0 and done.stderr
    assert not (server / "asked").exists()
