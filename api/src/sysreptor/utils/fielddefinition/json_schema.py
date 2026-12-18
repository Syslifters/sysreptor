import enum
import functools
import json
import resource
import subprocess
import sys
from pathlib import Path
from typing import Any, NamedTuple

import jsonschema
from jsonschema.exceptions import best_match
from referencing import Registry

MEMORY_LIMIT = 512 * 1024 * 1024


class JsonSchemaStatus(enum.StrEnum):
    OK = 'ok'
    INVALID_JSON = 'invalid_json'
    INVALID_DATA = 'invalid_data'
    INVALID_SCHEMA = 'invalid_schema'
    LIMIT_EXCEEDED = 'limit_exceeded'


class JsonSchemaResult(NamedTuple):
    status: JsonSchemaStatus
    details: str = ''


def format_json_schema_error(ex: Exception) -> str:
    def truncate(text, length):
        return text[:length] + ('...' if len(text) > length else '')

    # Do not use str(ex) for jsonschema errors: it contains the whole schema and instance
    if isinstance(ex, jsonschema.ValidationError|jsonschema.SchemaError):
        return f'{truncate(ex.message, 500)} (at {truncate(ex.json_path, 200)})'
    return truncate(str(ex), 500)


def validate_json_schemas_in_subprocess(items: list[tuple[str, Any]], timeout: float) -> list[JsonSchemaResult]:
    """
    Validate (JSON string, schema) pairs in a single child process.
    The timeout applies to all items in total, including process startup.
    """
    from sysreptor.utils.decorators import recursive_unfreeze

    # Values often share the same schema object: transfer it only once
    schemas = {str(id(schema)): schema for _, schema in items}
    data = {
        'timeout': timeout,
        # Field definitions contain tuples instead of lists, which jsonschema does not accept as arrays
        'schemas': {schema_id: recursive_unfreeze(schema) for schema_id, schema in schemas.items()},
        'items': [(value, str(id(schema))) for value, schema in items],
    }
    try:
        stdout = subprocess.run(
            args=[sys.executable, '-m', 'sysreptor.utils.fielddefinition.json_schema'],
            cwd=Path(__file__).parents[3],
            input=json.dumps(data).encode(),
            stdout=subprocess.PIPE,
            timeout=timeout,
            check=False,
        ).stdout
    except subprocess.TimeoutExpired as ex:
        # Use results that were written before the timeout
        stdout = ex.stdout or b''

    # One result per line. The text after the last newline is empty or an incomplete result.
    results = [JsonSchemaResult(*json.loads(line)) for line in stdout.split(b'\n')[:-1]]
    return results + [JsonSchemaResult(JsonSchemaStatus.LIMIT_EXCEEDED)] * (len(items) - len(results))


def main():
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT, MEMORY_LIMIT))
    data = json.loads(sys.stdin.buffer.read())
    # Fallback if the parent process dies before it is able to kill this process
    cpu_limit = int(data['timeout']) + 2
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_limit, cpu_limit))

    @functools.cache
    def get_validator(schema_id):
        schema = data['schemas'][schema_id]
        validator_cls = jsonschema.validators.validator_for(schema, default=jsonschema.Draft202012Validator)
        validator_cls.check_schema(schema)
        # Empty registry: do not resolve remote $refs
        return validator_cls(schema, registry=Registry())

    def validate(value, schema_id):
        try:
            instance = json.loads(value)
        except (ValueError, RecursionError) as ex:
            return JsonSchemaResult(JsonSchemaStatus.INVALID_JSON, format_json_schema_error(ex))

        try:
            error = best_match(get_validator(schema_id).iter_errors(instance))
        except MemoryError:
            return JsonSchemaResult(JsonSchemaStatus.LIMIT_EXCEEDED)
        except Exception as ex:
            # Invalid schema, unresolvable $ref, infinite recursion, etc.
            return JsonSchemaResult(JsonSchemaStatus.INVALID_SCHEMA, format_json_schema_error(ex))
        if error:
            return JsonSchemaResult(JsonSchemaStatus.INVALID_DATA, format_json_schema_error(error))
        return JsonSchemaResult(JsonSchemaStatus.OK)

    for value, schema_id in data['items']:
        sys.stdout.write(json.dumps(validate(value, schema_id)) + '\n')
        sys.stdout.flush()


if __name__ == '__main__':
    main()
