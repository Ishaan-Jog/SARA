import { useEffect, useState } from "react";
import { api } from "./api";

// One fetch of /departments per page load, shared by every caller.
let cache: Promise<Map<number, string>> | null = null;
const load = () => (cache ??= api.departments()
  .then((rows) => new Map(rows.map((d) => [d.id, d.name])))
  .catch((e) => { cache = null; throw e; }));

/** The department's name for an id, e.g. 16 -> "Water Supply Department". */
export function useDepartmentName(id: number | null | undefined): string | null {
  const [name, setName] = useState<string | null>(null);
  useEffect(() => {
    if (id == null) { setName(null); return; }
    let live = true;
    load().then((m) => live && setName(m.get(id) ?? null)).catch(() => live && setName(null));
    return () => { live = false; };
  }, [id]);
  return name;
}
