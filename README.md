# Markdown Reader

Small local markdown reader for opening markdown files, leaving persistent highlights/comments, and exporting those comments back into agent workflows.

## What changed

- no npm or Python package install
- uses a native file picker instead of manual workspace entry
- remembers the last opened document and restores it on launch
- stores annotations in shared user app data instead of the target repo
- exports annotations as JSON, markdown, or an agent-ready prompt

## Run

```bash
python server.py
```

Then open:

```text
http://127.0.0.1:8421
```

Optional:

```bash
python server.py --file C:\Users\bench\Code\ce-research\README.md --port 8422
```

## Storage

On Windows, annotations and last-opened state are stored under:

```text
%LOCALAPPDATA%\MarkdownReader
```

The shared annotation index is `annotations.json`, keyed by absolute file path. That means agents working in other repos can still read the same annotations as long as they know this app-data location.

## Export options

- `File JSON`: download annotations for the current file as structured data
- `File Markdown`: download annotations for the current file as markdown
- `Copy Agent Prompt`: copy a file-level prompt that an agent can use to iterate on docs

## Agentic research workflow

This reader works well as a scratch layer between source material and an agent run:

1. Open a markdown file you are reviewing during research.
2. Highlight passages that matter and leave comments with the claim to verify, question to answer, or change you want.
3. Re-open the file later or from another repo and keep building on the same annotation history stored in `%LOCALAPPDATA%\MarkdownReader`.
4. Use `Copy Agent Prompt` when you want to hand the current file and its annotations to an agent for a focused revision pass.
5. Use `File JSON` or `File Markdown` when you want to feed the notes into a larger research pipeline, combine them with other sources, or keep them as an artifact.

That setup is useful when an agent is doing repeated read -> annotate -> revise loops. The reader gives you persistent human notes tied to exact passages, while the exports give the agent structured context instead of forcing it to re-scan the whole document from scratch every time.

## Good next additions

- unresolved/resolved comment state
- heading-aware anchors in addition to quote/context
- diff view between doc revisions
- direct integration with Codex or other local agent runners
