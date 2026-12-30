# P&ID Reviewer

Screens P&ID PDFs for common design gaps and drawing inconsistencies. It runs on your own computer.

![How P&ID Reviewer works](assets/workflow.gif)

![P&ID Reviewer scanning a sample P&ID and finding issues](assets/pid_demo.gif)

## What It Checks

| Category | Example Checks |
| --- | --- |
| **Relief & Safety** | Missing PSV / relief device on pressure vessels and tanks |
| **Control Loops** | Loop completeness (transmitter, controller, control valve) |
| **Valve Fail Positions** | Missing fail-open / fail-closed (`FO` / `FC` / `FL`) labels |
| **Isolation for Maintenance** | Suction / discharge block valve checks on rotating equipment |
| **Line List & PFD Consistency** | Optional comparison against a line list (`.xlsx`/`.csv`) and PFD PDF |
| **Cross-Sheet Connectors** | Off-page connector (OPC) links across multiple P&ID sheets |
| **Reports** | Exports clean **`report.html`** and **`report.xlsx`** reports locally (no paid APIs) |

## Install

**Windows:** download `PIDReviewer.exe` from [Releases](https://github.com/anuptiwari2001/pid-reviewer/releases) and double-click it. It opens in your browser. The file is not code-signed, so Windows may ask you to confirm.

**Python 3.10+:**

```bash
pip install pid-reviewer
pid-reviewer
```

Without the browser:

```bash
pid-reviewer check ./pids --line-list lines.xlsx --pfd pfd.pdf --out ./review
```

## Limits

A screening aid, not an engineering approval. It needs vector PDFs with selectable text, does not trace piping end to end, and does not check sizing or set pressures. It was developed against one drafting style, so verify its results on yours.

## Your files

Uploads and reports are stored in `%LOCALAPPDATA%\PIDReviewer` on Windows, or `~/.local/share/PIDReviewer` elsewhere. Delete that folder to remove them. Reading notes with [Ollama](https://ollama.com) is optional and off by default.

## Licence

AGPL-3.0-or-later. Uses PyMuPDF (AGPL or commercial licence from Artifex).

## Connectivity checks

An ontology graph (sheets, line runs, equipment, instruments, valves, nozzles, off-page connectors) drives extra checks for routing, tagging, piping spec and safety. Results are in the `Inconsistency report` sheet of report.xlsx, relations in `Ontology`. Tracing is geometric, so verify each item on the drawing.
