# Architecture

The browser editor and Python service run on the same computer. The service listens on the loopback address and owns workflow validation and every file operation.

```mermaid
flowchart LR
    Editor["React canvas and run inspector"] -->|Local HTTP API| Server["Python service"]
    Interval["Interval scheduler"] --> Worker["Single job worker"]
    Watch["Stable file arrivals"] --> Planner["Graph planner"]
    Server --> Planner
    Planner -->|Preview token and file changes| Editor
    Planner --> Ledger["SQLite run journal"]
    Server --> Ledger
    Watch -->|Arrival checkpoints| Ledger
    Ledger --> Worker
    Worker --> Guard["Windows path policy"]
    Guard --> Files["Allowed personal folders"]
    Worker -->|Progress, results, and recovery evidence| Ledger
    Worker -->|Opt-in completion alerts| Windows["Windows notifications"]
```

- **Editor** stores drafts locally in the browser. Publishing validates and persists the versioned graph. Exports contain the graph, trigger type, and interval. Their source folder and activation settings are supplied on import.
- **Planner** takes a folder snapshot and routes eligible files through the graph. Manual execution rechecks the preview token. The watcher applies the same planner to new file identities after two consistent observations.
- **Journal** records a file operation before it starts and retains the evidence needed to reconcile an interruption. Retry selects unfinished operations. Undo requires matching file identity and content and an unoccupied original path.
- **Worker** handles one run at a time. The browser reads live step status from SQLite-backed run snapshots.
- **Windows path policy** applies before scanning, planning, or changing files. The watcher shares the same policy as manual runs and schedules.
