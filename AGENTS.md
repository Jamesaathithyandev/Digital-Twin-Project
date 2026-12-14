# Project instructions

- Start with the task, the relevant requirement or design section, and the nearest code and tests. Use targeted searches such as `rg` for callers and shared contracts. Expand only when a dependency, regression or missing fact requires it.
- Use `README.md` for setup and `documentations/STATUS.md` for the current milestone when needed. Use the document index to locate specific sections. Read source files, design documents and logs selectively.
- Use repository code, tests and lockfiles to establish current behavior. Use the specifications for intended behavior. If sources conflict, identify the exact conflict before changing scope or a shared contract. Treat proposed choices as provisional.
- Verify unfamiliar imports, APIs, commands and configuration keys against the installed version or official documentation. Report unverified claims as unverified. Playback fixtures and model substitutes must remain identifiable.
- Keep changes task-sized. Reuse existing interfaces where they fit. Keep dependency additions, restructuring and unrelated edits outside routine tasks.
- Preserve tenant and source boundaries, simulation and hardware provenance, and human approval before case publication. Keep held-out labels out of diagnostic inputs and retrieval. D1 and D2 start from the same authorized candidate pool.
- Run the smallest relevant checks first and broaden them when a shared contract changes. Report commands actually run, their results and remaining gaps. Update STATUS when verified progress or the next task changes.
- Build one modular monolith with feature-owned directories. Use the [build guide](documentations/CDT-DOC-032_Modular_Monolith_Build_Guide_v1.0.md) for the layout and the current stage. Add directories only when the assigned behavior needs them. Integrate backend features through their published in-process interfaces.
- Work on the requested stage or task. Start with checkpoint 01A when no later task has been selected. Work through one assigned checkpoint at a time. If its required checks fail, stay on that checkpoint. Report the actual results and wait for user approval before starting the next checkpoint.
