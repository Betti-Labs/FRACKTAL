"""FRACKTAL MCP server (MCP Python SDK 2.x, protocol 2026-07-28).

Run locally over stdio (default) or Streamable HTTP:

    python -m mcp_server.server
    FRACKTAL_TRANSPORT=streamable-http FRACKTAL_HOST=127.0.0.1 FRACKTAL_PORT=8765 \
        python -m mcp_server.server
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from mcp.server.mcpserver import MCPServer

from fracktal import __version__
from fracktal.store import FracktalStore, IntegrityError, StoreError, default_db_path

INSTRUCTIONS = """\
FRACKTAL is a local-first, persistent, lossless memory store for long-running
software and research work. All records are scope by project_id.

How to use it well:
1. At the start of an agent run, call restore_working_set(project_id) to get
   the latest checkpoint, open decisions and recent events. For a focused
   question, call build_context(project_id, query=..., token_budget=1500)
   instead of loading the whole history.
2. While working, record tool runs, file diffs and test results with the
   record_* tools. Record important choices with record_decision and mark
   them accepted, rejected or superseded later.
3. Create a checkpoint at milestones with a summary, plan and optional state.
   restore_checkpoint and rollback_to_checkpoint recover an earlier state.
4. Use agent_id to keep private working memory isolated from other agents.
   Records with visibility='shared' (the default) are visible to all agents
   in the same project.
5. Call verify_store to check SHA-256 integrity of stored content.

Do not store secrets in memory. Data stays on this machine in a local SQLite
database.
"""


def _dumps(value: Any) -> str:
    return json.dumps(value, indent=2, default=str, ensure_ascii=False)


def create_server(store: Optional[FracktalStore] = None) -> MCPServer:
    """Create an MCP server bound to ``store`` (or the default store)."""
    active_store = store or FracktalStore()
    server = MCPServer(
        name="Fracktal Memory",
        version=__version__,
        instructions=INSTRUCTIONS,
    )

    # ------------------------------------------------------------------
    # Core memory tools
    # ------------------------------------------------------------------

    @server.tool()
    def store_memory(
        content: str,
        tags: Optional[List[str]] = None,
        session_id: Optional[str] = None,
        kind: str = "text",
        project_id: Optional[str] = None,
        event_type: str = "note",
        source: Optional[str] = None,
        path: Optional[str] = None,
        summary: Optional[str] = None,
        agent_id: Optional[str] = None,
        visibility: str = "shared",
    ) -> str:
        """Store arbitrary content losslessly with metadata. Returns the memory id.

        visibility='shared' makes the record visible to all agents in the
        project; visibility='private' requires an agent_id and hides the
        record from other agents.
        """
        try:
            memory_id = active_store.store_memory(
                content=content,
                tags=tags,
                session_id=session_id,
                kind=kind,
                project_id=project_id,
                event_type=event_type,
                source=source,
                path=path,
                summary=summary,
                agent_id=agent_id,
                visibility=visibility,
            )
        except StoreError as exc:
            return _dumps({"error": str(exc)})
        return _dumps({"id": memory_id})

    @server.tool()
    def retrieve_memory(memory_id: str, agent_id: Optional[str] = None) -> str:
        """Retrieve a memory by ID. Fails if the content hash does not match."""
        try:
            result = active_store.retrieve_memory(memory_id, agent_id=agent_id)
        except IntegrityError as exc:
            return _dumps({"error": str(exc), "integrity": "failed"})
        if result:
            return _dumps(result)
        return _dumps({"error": "Memory not found."})

    @server.tool()
    def search_memories(
        query: str,
        limit: int = 5,
        project_id: Optional[str] = None,
        session_id: Optional[str] = None,
        kinds: Optional[List[str]] = None,
        event_types: Optional[List[str]] = None,
        tags: Optional[List[str]] = None,
        path: Optional[str] = None,
        agent_id: Optional[str] = None,
        include_private: bool = True,
    ) -> str:
        """Hybrid search: symbolic fingerprints + full-text BM25 (+ optional embeddings).

        An empty query returns the most recent scoped records. Use filters to
        keep projects and agents isolated.
        """
        results = active_store.search_memories(
            query=query,
            limit=limit,
            project_id=project_id,
            session_id=session_id,
            kinds=kinds,
            event_types=event_types,
            tags=tags,
            path=path,
            agent_id=agent_id,
            include_private=include_private,
        )
        return _dumps(
            [
                {
                    "id": r.id,
                    "preview": r.preview,
                    "score": r.score,
                    "tags": r.tags,
                    "session_id": r.session_id,
                    "project_id": r.project_id,
                    "kind": r.kind,
                    "event_type": r.event_type,
                    "path": r.path,
                    "summary": r.summary,
                    "agent_id": r.agent_id,
                    "scope": r.scope,
                    "timestamp": r.created_at,
                }
                for r in results
            ]
        )

    @server.tool()
    def list_recent_memories(
        session_id: Optional[str] = None,
        project_id: Optional[str] = None,
        limit: int = 20,
        agent_id: Optional[str] = None,
        exclude_tags: Optional[List[str]] = None,
    ) -> str:
        """List the most recent memories for a session or project."""
        results = active_store.list_recent_memories(
            session_id=session_id,
            project_id=project_id,
            limit=limit,
            agent_id=agent_id,
            exclude_tags=exclude_tags,
        )
        return _dumps(results)

    @server.tool()
    def get_memory_stats() -> str:
        """Get storage statistics: counts, compression ratio, database path."""
        return _dumps(active_store.get_stats())

    @server.tool()
    def optimize_corpus() -> str:
        """Update query-planner statistics and report storage statistics."""
        return _dumps(active_store.optimize_corpus())

    # ------------------------------------------------------------------
    # Execution history
    # ------------------------------------------------------------------

    @server.tool()
    def record_tool_run(
        project_id: str,
        tool_name: str,
        input_data: str,
        output_data: str,
        session_id: Optional[str] = None,
        status: str = "success",
        tags: Optional[List[str]] = None,
        agent_id: Optional[str] = None,
    ) -> str:
        """Persist a tool execution (input, output, status) as an event."""
        memory_id = active_store.record_tool_run(
            project_id=project_id,
            tool_name=tool_name,
            input_data=input_data,
            output_data=output_data,
            session_id=session_id,
            status=status,
            tags=tags,
            agent_id=agent_id,
        )
        return _dumps({"id": memory_id})

    @server.tool()
    def record_file_change(
        project_id: str,
        file_path: str,
        diff: str,
        session_id: Optional[str] = None,
        tags: Optional[List[str]] = None,
        agent_id: Optional[str] = None,
    ) -> str:
        """Store a file diff or snapshot for a project."""
        memory_id = active_store.record_file_change(
            project_id=project_id,
            file_path=file_path,
            diff=diff,
            session_id=session_id,
            tags=tags,
            agent_id=agent_id,
        )
        return _dumps({"id": memory_id})

    @server.tool()
    def record_test_result(
        project_id: str,
        test_name: str,
        result: str,
        output: str,
        session_id: Optional[str] = None,
        tags: Optional[List[str]] = None,
        agent_id: Optional[str] = None,
    ) -> str:
        """Store the outcome of a test run."""
        memory_id = active_store.record_test_result(
            project_id=project_id,
            test_name=test_name,
            result=result,
            output=output,
            session_id=session_id,
            tags=tags,
            agent_id=agent_id,
        )
        return _dumps({"id": memory_id})

    @server.tool()
    def list_events(
        project_id: Optional[str] = None,
        event_type: Optional[str] = None,
        limit: int = 50,
        session_id: Optional[str] = None,
        agent_id: Optional[str] = None,
    ) -> str:
        """List structured events, newest first, with optional filters."""
        events = active_store.list_events(
            project_id=project_id,
            event_type=event_type,
            limit=limit,
            session_id=session_id,
            agent_id=agent_id,
        )
        return _dumps(events)

    # ------------------------------------------------------------------
    # Decisions
    # ------------------------------------------------------------------

    @server.tool()
    def record_decision(
        project_id: str,
        title: str,
        rationale: str = "",
        status: str = "open",
        session_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        tags: Optional[List[str]] = None,
        supersedes: Optional[str] = None,
    ) -> str:
        """Record a project decision. Use supersedes to replace an old decision."""
        try:
            decision_id = active_store.record_decision(
                project_id=project_id,
                title=title,
                rationale=rationale,
                status=status,
                session_id=session_id,
                agent_id=agent_id,
                tags=tags,
                supersedes=supersedes,
            )
        except StoreError as exc:
            return _dumps({"error": str(exc)})
        return _dumps({"id": decision_id})

    @server.tool()
    def update_decision_status(
        decision_id: str,
        status: str,
        superseded_by: Optional[str] = None,
    ) -> str:
        """Change a decision status: open, accepted, rejected or superseded."""
        try:
            decision = active_store.update_decision_status(
                decision_id=decision_id, status=status, superseded_by=superseded_by
            )
        except StoreError as exc:
            return _dumps({"error": str(exc)})
        return _dumps(decision)

    @server.tool()
    def list_decisions(
        project_id: str,
        status: Optional[str] = None,
        include_superseded: bool = False,
        limit: int = 50,
    ) -> str:
        """List decisions for a project, newest first."""
        return _dumps(
            active_store.list_decisions(
                project_id=project_id,
                status=status,
                include_superseded=include_superseded,
                limit=limit,
            )
        )

    # ------------------------------------------------------------------
    # Checkpoints and working set
    # ------------------------------------------------------------------

    @server.tool()
    def create_checkpoint(
        project_id: str,
        content: str,
        summary: Optional[str] = None,
        plan: Optional[str] = None,
        session_id: Optional[str] = None,
        tags: Optional[List[str]] = None,
        state: Optional[Dict[str, Any]] = None,
        parent_id: Optional[str] = None,
        agent_id: Optional[str] = None,
    ) -> str:
        """Create a checkpoint with content, plan and optional structured state.

        state can hold open_tasks, next_steps, files, active_decisions, etc.
        """
        checkpoint_id = active_store.create_checkpoint(
            project_id=project_id,
            content=content,
            summary=summary,
            plan=plan,
            session_id=session_id,
            tags=tags,
            state=state,
            parent_id=parent_id,
            agent_id=agent_id,
        )
        return _dumps({"id": checkpoint_id})

    @server.tool()
    def get_latest_checkpoint(
        project_id: str,
        session_id: Optional[str] = None,
        agent_id: Optional[str] = None,
    ) -> str:
        """Return the latest checkpoint for a project, or an error object."""
        checkpoint = active_store.get_latest_checkpoint(
            project_id, session_id=session_id, agent_id=agent_id
        )
        if not checkpoint:
            return _dumps({"error": "No checkpoint available"})
        return _dumps(checkpoint)

    @server.tool()
    def list_checkpoints(project_id: str, limit: int = 20) -> str:
        """List checkpoints for a project, newest first, with parent links."""
        checkpoints = active_store.list_checkpoints(project_id, limit=limit)
        return _dumps(
            [
                {
                    "id": c["id"],
                    "summary": c["summary"],
                    "plan": c["plan"],
                    "parent_id": c["parent_id"],
                    "created_at": c["created_at"],
                    "state": c["state"],
                }
                for c in checkpoints
            ]
        )

    @server.tool()
    def restore_checkpoint(
        checkpoint_id: str,
        project_id: Optional[str] = None,
        session_id: Optional[str] = None,
        agent_id: Optional[str] = None,
    ) -> str:
        """Restore an earlier checkpoint and log the restore in the history."""
        try:
            result = active_store.restore_checkpoint(
                checkpoint_id,
                project_id=project_id,
                session_id=session_id,
                agent_id=agent_id,
            )
        except StoreError as exc:
            return _dumps({"error": str(exc)})
        return _dumps(result)

    @server.tool()
    def rollback_to_checkpoint(
        checkpoint_id: str,
        session_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        summary: Optional[str] = None,
    ) -> str:
        """Revert the working set by creating a new checkpoint from an old one."""
        try:
            result = active_store.rollback_to_checkpoint(
                checkpoint_id,
                session_id=session_id,
                agent_id=agent_id,
                summary=summary,
            )
        except StoreError as exc:
            return _dumps({"error": str(exc)})
        return _dumps(result)

    @server.tool()
    def restore_working_set(
        project_id: str,
        recent_limit: int = 20,
        session_id: Optional[str] = None,
        agent_id: Optional[str] = None,
    ) -> str:
        """Return the latest checkpoint, open decisions and recent grouped events."""
        data = active_store.restore_working_set(
            project_id=project_id,
            recent_limit=recent_limit,
            session_id=session_id,
            agent_id=agent_id,
        )
        return _dumps(data)

    @server.tool()
    def build_context(
        project_id: str,
        query: Optional[str] = None,
        token_budget: int = 2000,
        session_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        max_items: int = 8,
    ) -> str:
        """Build a token-bounded context pack for a focused question.

        Use this instead of restore_working_set when the history is large or
        the question is specific. token_budget is an estimate (~4 chars/token).
        """
        try:
            context = active_store.build_context(
                project_id=project_id,
                query=query,
                token_budget=token_budget,
                session_id=session_id,
                agent_id=agent_id,
                max_items=max_items,
            )
        except StoreError as exc:
            return _dumps({"error": str(exc)})
        return _dumps(context)

    @server.tool()
    def build_fractal_context(
        project_id: str,
        query: Optional[str] = None,
        token_budget: int = 2000,
        session_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        max_items: int = 12,
        mode: str = "expanded",
    ) -> str:
        """Build an evidence-traceable fractal context pack.

        mode='expanded' includes full evidence where the budget allows;
        mode='outline' returns only the compact working set of references.
        Items that do not fit stay in 'references' and can be expanded
        exactly with expand_evidence(ids).
        """
        try:
            context = active_store.build_fractal_context(
                project_id=project_id,
                query=query,
                token_budget=token_budget,
                session_id=session_id,
                agent_id=agent_id,
                max_items=max_items,
                mode=mode,
            )
        except (StoreError, ValueError) as exc:
            return _dumps({"error": str(exc)})
        return _dumps(context)

    @server.tool()
    def expand_evidence(
        ids: List[str],
        agent_id: Optional[str] = None,
        project_id: Optional[str] = None,
        token_budget: Optional[int] = None,
    ) -> str:
        """Expand context reference ids into exact, full, model-readable evidence."""
        return _dumps(
            active_store.expand_evidence(
                ids, agent_id=agent_id, project_id=project_id, token_budget=token_budget
            )
        )

    @server.tool()
    def aiwg_sync(
        action: str,
        project_id: str,
        aiwg_dir: Optional[str] = None,
        query: Optional[str] = None,
        token_budget: int = 1500,
    ) -> str:
        """Optional AIWG interoperability: import, status or export.

        import reads .aiwg/ artifacts incrementally; status reports changes;
        export writes .aiwg/fracktal/working-set.md for AIWG workflows.
        """
        from fracktal import aiwg as aiwg_mod

        directory = aiwg_dir or aiwg_mod.discover_aiwg(Path.cwd())
        if directory is None:
            return _dumps({"error": "No .aiwg directory found. Pass aiwg_dir."})
        if action == "import":
            return _dumps(aiwg_mod.import_aiwg(active_store, project_id, directory))
        if action == "status":
            return _dumps(aiwg_mod.status(active_store, project_id, directory))
        if action == "export":
            return _dumps(
                aiwg_mod.export_context(
                    active_store,
                    project_id,
                    directory,
                    query=query,
                    token_budget=token_budget,
                )
            )
        return _dumps({"error": f"Unknown action: {action}. Use import, status or export."})

    @server.tool()
    def compact_memory(
        project_id: str,
        use_repair: bool = True,
        use_templates: bool = True,
        adaptive: bool = True,
        level: int = 3,
    ) -> str:
        """Compact one project with the adaptive fractal codec.

        Uses content-defined chunks, recursive grammar rules and shared
        templates. Skips compaction when the archive would not be smaller.
        """
        return _dumps(
            active_store.compact_project(
                project_id,
                use_repair=use_repair,
                use_templates=use_templates,
                adaptive=adaptive,
                level=level,
            )
        )

    @server.tool()
    def verify_store(repair: bool = False) -> str:
        """Check SHA-256 integrity of every stored record. Optionally repair indexes."""
        return _dumps(active_store.verify_integrity(repair=repair))

    # ------------------------------------------------------------------
    # Resources
    # ------------------------------------------------------------------

    @server.resource("fracktal://projects", mime_type="application/json")
    def projects_resource() -> str:
        """Project summary: record counts and storage statistics."""
        return _dumps(active_store.get_stats())

    @server.resource("fracktal://project/{project_id}/working-set", mime_type="application/json")
    def working_set_resource(project_id: str) -> str:
        """Latest checkpoint, open decisions and recent events for a project."""
        return _dumps(active_store.restore_working_set(project_id))

    @server.resource("fracktal://project/{project_id}/context", mime_type="application/json")
    def context_resource(project_id: str) -> str:
        """Default token-bounded context pack (2000 tokens) for a project."""
        return _dumps(active_store.build_context(project_id, token_budget=2000))

    return server


def main() -> None:
    store = FracktalStore()
    server = create_server(store)
    transport = os.getenv("FRACKTAL_TRANSPORT", "stdio").lower()
    if transport in {"http", "streamable-http", "streamable_http"}:
        host = os.getenv("FRACKTAL_HOST", "127.0.0.1")
        port = int(os.getenv("FRACKTAL_PORT", "8765"))
        server.run("streamable-http", host=host, port=port)
    else:
        server.run("stdio")


if __name__ == "__main__":
    main()
