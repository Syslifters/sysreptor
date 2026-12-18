import enum
import json
import re
import resource
import subprocess
import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import NamedTuple

MEMORY_LIMIT = 512 * 1024 * 1024


def run_limited_subprocess(module: str, data: dict, timeout: float) -> list:
    """
    Run a python module that calls limited_subprocess_main() and return its results.
    Results are incomplete if the child process exceeded its limits.
    """
    try:
        stdout = subprocess.run(
            args=[sys.executable, '-m', module],
            cwd=Path(__file__).parents[3],
            input=json.dumps(data | {'timeout': timeout}).encode(),
            stdout=subprocess.PIPE,
            timeout=timeout,
            check=False,
        ).stdout
    except subprocess.TimeoutExpired as ex:
        # Use results that were written before the timeout
        stdout = ex.stdout or b''
    # One result per line. The text after the last newline is empty or an incomplete result.
    return [json.loads(line) for line in stdout.split(b'\n')[:-1]]


def limited_subprocess_main(fn: Callable[[dict], Iterable]):
    """
    Entrypoint of the child process. fn receives the data and yields JSON serializable results.
    """
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT, MEMORY_LIMIT))
    data = json.loads(sys.stdin.buffer.read())
    # Fallback if the parent process dies before it is able to kill this process
    cpu_limit = int(data['timeout']) + 2
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_limit, cpu_limit))

    for res in fn(data):
        sys.stdout.write(json.dumps(res) + '\n')
        sys.stdout.flush()


class RegexStatus(enum.StrEnum):
    MATCH = 'match'
    NO_MATCH = 'no_match'
    INVALID_PATTERN = 'invalid_pattern'
    LIMIT_EXCEEDED = 'limit_exceeded'


class RegexResult(NamedTuple):
    status: RegexStatus
    details: str = ''


def match_regex_in_subprocess(items: list[tuple[str, str]], timeout: float) -> list[RegexResult]:
    """
    Match (value, pattern) pairs in a single child process.
    The timeout applies to all items in total, including process startup.
    """
    # Values often share the same pattern: transfer it only once
    patterns = {pattern: idx for idx, pattern in enumerate(dict.fromkeys(pattern for _, pattern in items))}
    results = run_limited_subprocess(
        module=__name__,
        data={'patterns': list(patterns), 'items': [(value, patterns[pattern]) for value, pattern in items]},
        timeout=timeout,
    )
    return [RegexResult(*res) for res in results] + \
        [RegexResult(RegexStatus.LIMIT_EXCEEDED)] * (len(items) - len(results))


def match_all(data):
    for value, pattern_idx in data['items']:
        try:
            # re.match caches compiled patterns
            yield RegexResult(RegexStatus.MATCH if re.match(data['patterns'][pattern_idx], value) else RegexStatus.NO_MATCH)
        except MemoryError:
            yield RegexResult(RegexStatus.LIMIT_EXCEEDED)
        except Exception as ex:
            # Syntax error, too many repetitions, too deeply nested, etc.
            yield RegexResult(RegexStatus.INVALID_PATTERN, str(ex)[:500])


if __name__ == '__main__':
    limited_subprocess_main(match_all)
