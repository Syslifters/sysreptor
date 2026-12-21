import type { JsonSchemaValidationResult } from "@sysreptor/markdown/editor/jsonSchemaValidation";
import { workerUrlPolicy } from "~/plugins/trustedtypes";
import jsonSchemaWorkerUrl from "~/workers/jsonSchemaWorker?worker&url";
import { useWorkerQueue } from "./workerQueue";

export function useJsonSchemaValidation() {
  const jsonSchemaWorker = useWorkerQueue<{ value: string, schema: string }, JsonSchemaValidationResult>(
    'jsonSchemaWorker',
    () => new Worker(workerUrlPolicy.createScriptURL!(jsonSchemaWorkerUrl) as string, { type: 'module' }),
    { timeout: 500 },
  );

  function validate(value: string, schema: Record<string, any>) {
    return jsonSchemaWorker.run({ value, schema: JSON.stringify(schema) });
  }

  return { validate };
}
