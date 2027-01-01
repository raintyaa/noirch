"""FastAPI application factory for the authenticated local Noirch control plane."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from noirch import __version__
from noirch.adapters.base import WorkerAdapter
from noirch.runtime.loop import ApprovalDecision
from noirch.server.schemas import (
    AgentDetailResponse,
    ApprovalResponse,
    ArtifactContentResponse,
    ArtifactSummary,
    CancelTaskResponse,
    ChannelSummary,
    ChannelUsageResponse,
    CreateAgentRequest,
    CreateTaskRequest,
    CreateTaskResponse,
    DeleteChannelResponse,
    EventEnvelopeResponse,
    GitStatusResponse,
    HealthResponse,
    InitWorkspaceRequest,
    InspectWorkspaceRequest,
    InspectWorkspaceResponse,
    MessageResponse,
    ModelCatalogResponse,
    ModelCheckResponse,
    OpenWorkspaceRequest,
    ProjectFileContentResponse,
    ProjectFilesResponse,
    RecentWorkspaceResponse,
    RespondApprovalRequest,
    RespondApprovalResponse,
    ResumeTaskResponse,
    RolePresetResponse,
    SyncLibraryResponse,
    TaskResponse,
    UpdateAgentRequest,
    UpdateWorkspaceSettingsRequest,
    UploadedImageResponse,
    UploadImageRequest,
    WorkspaceLibraryResponse,
    WorkspaceResponse,
)
from noirch.server.security import (
    ALLOWED_ORIGIN_REGEX,
    ServerConfig,
    is_allowed_origin,
    verify_bearer_token,
    verify_ws_token,
)
from noirch.server.service import OrchestratorService
from noirch.tools import ToolExecutionError, ToolSecurityError
from noirch.workspace.isolation import IsolationError
from noirch.workspace.loader import WorkspaceConfig, WorkspaceLoadError
from noirch.workspace.recent import RecentWorkspacesStore
from noirch.workspace.vision import VisionError


def create_app(
    *,
    workspace: WorkspaceConfig,
    server_config: ServerConfig,
    adapter: WorkerAdapter,
    recent_store: RecentWorkspacesStore | None = None,
) -> FastAPI:
    """Create a FastAPI app enforcing loopback-only Origin checks and Bearer auth."""
    service = OrchestratorService(
        workspace=workspace,
        adapter=adapter,
        recent_store=recent_store,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        service.start()
        try:
            yield
        finally:
            await service.close()

    app = FastAPI(
        title="Noirch Local Control Plane",
        version=__version__,
        lifespan=lifespan,
    )
    app.state.service = service
    app.state.server_config = server_config

    @app.middleware("http")
    async def enforce_origin_and_auth(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        origin = request.headers.get("origin")
        if not is_allowed_origin(origin):
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"detail": "Origin not allowed."},
            )
        if request.method != "OPTIONS" and request.url.path.startswith("/api/"):
            auth_header = request.headers.get("authorization")
            if request.method == "GET" and request.url.path == "/api/attachments/file":
                ok_auth = verify_ws_token(
                    auth_header,
                    request.query_params.get("token"),
                    server_config.token,
                )
            else:
                ok_auth = verify_bearer_token(auth_header, server_config.token)
            if not ok_auth:
                return JSONResponse(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    content={"detail": "Invalid or missing bearer token."},
                )
        return await call_next(request)

    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=ALLOWED_ORIGIN_REGEX,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        allow_credentials=False,
    )

    @app.get("/api/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse(status="ok", version=__version__, workspace=service.workspace.name)

    @app.get("/api/workspace", response_model=WorkspaceResponse)
    async def get_workspace() -> WorkspaceResponse:
        return service.get_workspace_response()

    @app.get("/api/workspaces/recent", response_model=list[RecentWorkspaceResponse])
    async def list_recent_workspaces() -> list[RecentWorkspaceResponse]:
        return service.list_recent_workspaces()

    @app.post("/api/workspaces/inspect", response_model=InspectWorkspaceResponse)
    async def inspect_workspace(body: InspectWorkspaceRequest) -> InspectWorkspaceResponse:
        return service.inspect_workspace(body.path)

    @app.post("/api/workspaces/open", response_model=WorkspaceResponse)
    async def open_workspace(body: OpenWorkspaceRequest) -> WorkspaceResponse:
        try:
            return await service.switch_workspace(body.path)
        except WorkspaceLoadError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/workspaces/scratch", response_model=WorkspaceResponse)
    async def open_scratch_workspace() -> WorkspaceResponse:
        try:
            return await service.switch_to_scratch_workspace()
        except (WorkspaceLoadError, OSError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/workspaces/init", response_model=WorkspaceResponse, status_code=201)
    async def init_workspace_route(body: InitWorkspaceRequest) -> WorkspaceResponse:
        try:
            return await service.init_and_switch_workspace(
                path=body.path,
                name=body.name,
                template=body.template,
                layout=body.layout,
                create_dir=body.create_dir,
            )
        except FileExistsError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (WorkspaceLoadError, OSError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/workspace/check", response_model=ModelCheckResponse)
    async def check_workspace_models() -> ModelCheckResponse:
        return await service.check_models()

    @app.get("/api/models", response_model=ModelCatalogResponse)
    async def list_models() -> ModelCatalogResponse:
        return await service.list_available_models()

    @app.get("/api/workspace/role-presets", response_model=list[RolePresetResponse])
    async def list_role_presets() -> list[RolePresetResponse]:
        return service.list_role_presets()

    @app.get("/api/workspace/library", response_model=WorkspaceLibraryResponse)
    async def get_workspace_library() -> WorkspaceLibraryResponse:
        return service.get_workspace_library()

    @app.post("/api/workspace/library/sync", response_model=SyncLibraryResponse)
    async def sync_workspace_library() -> SyncLibraryResponse:
        return service.sync_library()

    @app.get("/api/workspace/agents/{agent_id}", response_model=AgentDetailResponse)
    async def get_agent_detail(agent_id: str) -> AgentDetailResponse:
        try:
            return service.get_agent_detail(agent_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except WorkspaceLoadError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/workspace/agents", response_model=WorkspaceResponse, status_code=201)
    async def create_agent(body: CreateAgentRequest) -> WorkspaceResponse:
        try:
            return service.create_agent(
                agent_id=body.id,
                name=body.name,
                role=body.role,
                model=body.model,
                system_prompt=body.system_prompt,
                temperature=body.temperature,
            )
        except FileExistsError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except WorkspaceLoadError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.put("/api/workspace/agents/{agent_id}", response_model=WorkspaceResponse)
    async def update_agent(agent_id: str, body: UpdateAgentRequest) -> WorkspaceResponse:
        try:
            return service.update_agent(
                agent_id,
                name=body.name,
                role=body.role,
                model=body.model,
                system_prompt=body.system_prompt,
                temperature=body.temperature,
                update_temperature="temperature" in body.model_fields_set,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except WorkspaceLoadError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/workspace/agents/{agent_id}", response_model=WorkspaceResponse)
    async def delete_agent(agent_id: str) -> WorkspaceResponse:
        try:
            return service.delete_agent(agent_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except WorkspaceLoadError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.put("/api/workspace/settings", response_model=WorkspaceResponse)
    async def update_workspace_settings(
        body: UpdateWorkspaceSettingsRequest,
    ) -> WorkspaceResponse:
        try:
            return service.update_workspace_settings(
                name=body.name,
                lead_agent_id=body.lead_agent_id,
                approval_on=body.approval_on,
                max_turns_per_task=body.max_turns_per_task,
                max_hops_per_request=body.max_hops_per_request,
                packet_char_budget=body.packet_char_budget,
                turn_timeout_seconds=body.turn_timeout_seconds,
                tools_enabled=body.tools_enabled,
                tools_read_only=body.tools_read_only,
                tools_file_write=body.tools_file_write,
                tools_shell_exec=body.tools_shell_exec,
                max_tool_steps_per_turn=body.max_tool_steps_per_turn,
                command_timeout_seconds=body.command_timeout_seconds,
                active_rules=body.active_rules,
                active_skills=body.active_skills,
            )
        except WorkspaceLoadError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/workspace/files", response_model=ProjectFilesResponse)
    async def list_project_files(path: str = Query(default=".")) -> ProjectFilesResponse:
        try:
            return service.list_project_files(path)
        except (ToolSecurityError, ToolExecutionError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/workspace/file", response_model=ProjectFileContentResponse)
    async def read_project_file(path: str = Query(min_length=1)) -> ProjectFileContentResponse:
        try:
            return service.read_project_file(path)
        except (ToolSecurityError, ToolExecutionError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/workspace/git", response_model=GitStatusResponse)
    async def get_git_status() -> GitStatusResponse:
        return await service.get_git_status()

    @app.get("/api/channels/{channel_id}/events", response_model=list[EventEnvelopeResponse])
    async def get_channel_events(channel_id: str) -> list[EventEnvelopeResponse]:
        try:
            return service.list_channel_events(channel_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/channels/{channel_id}/usage", response_model=ChannelUsageResponse)
    async def get_channel_usage(channel_id: str) -> ChannelUsageResponse:
        try:
            return service.get_channel_usage(channel_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/channels", response_model=list[ChannelSummary])
    async def list_channels() -> list[ChannelSummary]:
        return service.list_channels()

    @app.delete("/api/channels/{channel_id}", response_model=DeleteChannelResponse)
    async def delete_channel(channel_id: str) -> DeleteChannelResponse:
        try:
            await service.delete_channel(channel_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return DeleteChannelResponse(channel_id=channel_id, deleted=True)

    @app.get("/api/channels/{channel_id}/transcript", response_model=list[MessageResponse])
    async def get_transcript(channel_id: str) -> list[MessageResponse]:
        try:
            return service.get_transcript(channel_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/tasks", response_model=list[TaskResponse])
    async def list_tasks(
        channel_id: str | None = Query(default=None),
    ) -> list[TaskResponse]:
        try:
            return service.list_tasks(channel_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/attachments/images", response_model=UploadedImageResponse, status_code=201)
    async def upload_image(body: UploadImageRequest) -> UploadedImageResponse:
        try:
            return service.upload_image(
                filename=body.filename,
                media_type=body.media_type,
                data_base64=body.data_base64,
            )
        except VisionError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/attachments/file")
    async def get_attachment_file(path: str = Query(min_length=1)) -> Response:
        try:
            raw, mime = service.read_attachment_image(path)
        except (ToolSecurityError, ToolExecutionError, VisionError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return Response(
            content=raw,
            media_type=mime,
            headers={"Cache-Control": "private, max-age=3600"},
        )

    @app.post("/api/tasks", response_model=CreateTaskResponse, status_code=201)
    async def create_task(body: CreateTaskRequest) -> CreateTaskResponse:
        cleaned = body.request.strip()
        attachments = [p.strip() for p in (body.attachments or []) if p.strip()]
        if not cleaned and not attachments:
            raise HTTPException(
                status_code=400,
                detail="Request text or at least one image attachment is required.",
            )
        try:
            channel, root_task = service.start_new_task(
                cleaned,
                model_override=body.model_override,
                channel_id=body.channel_id,
                active_rules=body.active_rules,
                active_skills=body.active_skills,
                attachments=attachments or None,
            )
        except (ToolSecurityError, ToolExecutionError, VisionError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return CreateTaskResponse(
            channel_id=channel.id,
            root_task_id=root_task.id,
            status=root_task.status.value,
        )

    @app.post("/api/tasks/{task_id}/resume", response_model=ResumeTaskResponse)
    async def resume_task(task_id: str) -> ResumeTaskResponse:
        try:
            channel_id, root_task_id = service.resume_task(task_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return ResumeTaskResponse(
            channel_id=channel_id,
            root_task_id=root_task_id,
            task_id=task_id,
            status="running",
        )

    @app.post("/api/tasks/{task_id}/cancel", response_model=CancelTaskResponse)
    async def cancel_task(task_id: str) -> CancelTaskResponse:
        try:
            cancelled = service.cancel_task(task_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return CancelTaskResponse(cancelled_task_ids=cancelled)

    @app.get("/api/approvals/pending", response_model=list[ApprovalResponse])
    async def list_pending_approvals(
        channel_id: str | None = Query(default=None),
    ) -> list[ApprovalResponse]:
        return service.list_pending_approvals(channel_id)

    @app.post("/api/approvals/{approval_id}/respond", response_model=RespondApprovalResponse)
    async def respond_approval(
        approval_id: str,
        body: RespondApprovalRequest,
    ) -> RespondApprovalResponse:
        try:
            service.respond_approval(
                approval_id,
                ApprovalDecision(
                    choice=body.choice,
                    feedback=body.feedback,
                    extra_turns=body.extra_turns,
                ),
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return RespondApprovalResponse(approval_id=approval_id, accepted=True)

    @app.get("/api/tasks/{task_id}/artifacts", response_model=list[ArtifactSummary])
    async def list_artifacts(task_id: str) -> list[ArtifactSummary]:
        try:
            return service.list_artifacts(task_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except IsolationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get(
        "/api/tasks/{task_id}/artifacts/{filename:path}",
        response_model=ArtifactContentResponse,
    )
    async def read_artifact(task_id: str, filename: str) -> ArtifactContentResponse:
        try:
            return service.read_artifact(task_id, filename)
        except (IsolationError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.websocket("/ws/events")
    async def events_websocket(websocket: WebSocket) -> None:
        if not is_allowed_origin(websocket.headers.get("origin")):
            await websocket.close(code=1008)
            return
        if not verify_ws_token(
            websocket.headers.get("authorization"),
            websocket.query_params.get("token"),
            server_config.token,
        ):
            await websocket.close(code=4401)
            return

        raw_after = websocket.query_params.get("after_seq", "0")
        try:
            cursor = max(int(raw_after), 0)
        except ValueError:
            await websocket.close(code=1008)
            return
        channel_filter = websocket.query_params.get("channel_id")

        await websocket.accept()
        wakeup = service.subscribe_events()
        ws_gen = service.workspace_generation
        stream_ver = service.stream_version
        initial_streams = service.get_live_streams(channel_filter)
        try:
            if initial_streams:
                await websocket.send_json(
                    {
                        "seq": 0,
                        "event_id": f"stream-{stream_ver}",
                        "type": "stream_snapshot",
                        "channel_id": channel_filter,
                        "task_id": None,
                        "timestamp": datetime.now(UTC).isoformat(),
                        "payload": {"streams": initial_streams},
                    }
                )
            while True:
                if service.workspace_generation != ws_gen:
                    ws_gen = service.workspace_generation
                    cursor = 0
                    stream_ver = service.stream_version
                    await websocket.send_json(
                        {
                            "seq": 0,
                            "event_id": f"workspace-switch-{ws_gen}",
                            "type": "workspace_switched",
                            "channel_id": None,
                            "task_id": None,
                            "timestamp": datetime.now(UTC).isoformat(),
                            "payload": {
                                "workspace": service.workspace.name,
                                "root_dir": str(service.workspace.root_dir),
                            },
                        }
                    )
                events = service.list_event_envelopes(
                    channel_id=channel_filter,
                    after_seq=cursor,
                )
                for envelope in events:
                    await websocket.send_json(envelope)
                    seq_val = envelope.get("seq")
                    if isinstance(seq_val, int):
                        cursor = seq_val
                if service.stream_version != stream_ver:
                    stream_ver = service.stream_version
                    await websocket.send_json(
                        {
                            "seq": 0,
                            "event_id": f"stream-{stream_ver}",
                            "type": "stream_snapshot",
                            "channel_id": channel_filter,
                            "task_id": None,
                            "timestamp": datetime.now(UTC).isoformat(),
                            "payload": {
                                "streams": service.get_live_streams(channel_filter),
                            },
                        }
                    )
                wakeup.clear()
                try:
                    await asyncio.wait_for(wakeup.wait(), timeout=0.5)
                except TimeoutError:
                    continue
        except (WebSocketDisconnect, asyncio.CancelledError):
            return
        finally:
            service.unsubscribe_events(wakeup)

    return app
