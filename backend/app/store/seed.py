from __future__ import annotations

import time
from typing import Dict, Optional

from app.models.domain import CanvasConnector, CanvasNode, CanvasState, NodeKind

DEMO_OWNER_ID = "usr_owner_1"
DEMO_OWNER_EMAIL = "sarah.miller@company.com"
DEMO_OWNER_NAME = "Sarah Miller"
DEMO_OWNER_PASSWORD = "demo1234!"
DEMO_VIDEO_SESSION_ID = "ses_demo_video"
DEMO_SHORTENER_SESSION_ID = "ses_demo_url_shortener"


def create_empty_canvas() -> CanvasState:
    return CanvasState(schema_version=1, nodes={}, connectors={}, strokes={})


def _make_node(
    node_id: str,
    component_type: str,
    category: str,
    label: str,
    x: float,
    y: float,
    actor_id: str,
    now_ms: int,
    width: float = 148,
    height: float = 74,
    kind: NodeKind = "component",
    fill: Optional[str] = None,
) -> CanvasNode:
    return CanvasNode(
        id=node_id,
        kind=kind,
        componentType=component_type,
        category=category,
        label=label,
        x=x,
        y=y,
        width=width,
        height=height,
        fill=fill,
        zIndex=1,
        updatedAt=now_ms,
        updatedBy=actor_id,
    )


def create_video_streaming_template(actor_id: str) -> CanvasState:
    now_ms = int(time.time() * 1000)
    nodes: Dict[str, CanvasNode] = {
        "n_client": _make_node("n_client", "browser_mobile", "Network", "Mobile & Web Clients", 60, 220, actor_id, now_ms),
        "n_cdn": _make_node("n_cdn", "cdn", "Network", "CDN (Edge Delivery)", 260, 100, actor_id, now_ms),
        "n_lb": _make_node("n_lb", "load_balancer", "Network", "Global Load Balancer", 260, 260, actor_id, now_ms),
        "n_gw": _make_node("n_gw", "api_gateway", "Network", "API Gateway", 460, 260, actor_id, now_ms),
        "n_upload": _make_node("n_upload", "service", "General", "Video Upload Service", 670, 120, actor_id, now_ms),
        "n_queue": _make_node("n_queue", "queue", "Messaging", "Ingestion Queue (Kafka)", 880, 120, actor_id, now_ms),
        "n_worker": _make_node("n_worker", "worker", "Compute", "Transcoding Workers", 1090, 120, actor_id, now_ms),
        "n_s3_raw": _make_node("n_s3_raw", "object_storage", "Data", "Raw Video S3", 1300, 120, actor_id, now_ms),
        "n_play": _make_node("n_play", "service", "General", "Playback Service", 670, 320, actor_id, now_ms),
        "n_cache": _make_node("n_cache", "cache", "Data", "Redis Cache", 900, 380, actor_id, now_ms),
        "n_db": _make_node("n_db", "relational_db", "Data", "Metadata DB (Postgres)", 670, 470, actor_id, now_ms),
        "n_note": _make_node(
            "n_note",
            "sticky_note",
            "General",
            "Requirements:\n• 50M DAU\n• <200ms playback\n• Adaptive bitrate",
            60,
            400,
            actor_id,
            now_ms,
            width=210,
            height=120,
            kind="sticky",
            fill="#fef3c7",
        ),
    }

    def conn(
        cid: str,
        src: str,
        dst: str,
        label: str,
        style: str = "straight",
        line_style: str = "solid",
    ) -> CanvasConnector:
        return CanvasConnector(
            id=cid,
            fromNodeId=src,
            toNodeId=dst,
            label=label,
            style=style,  # type: ignore[arg-type]
            lineStyle=line_style,  # type: ignore[arg-type]
            strokeWidth=2,
            color="#475569",
            arrowStart=False,
            arrowEnd=True,
            updatedAt=now_ms,
            updatedBy=actor_id,
        )

    connectors: Dict[str, CanvasConnector] = {
        "c1": conn("c1", "n_client", "n_cdn", "HLS/DASH"),
        "c2": conn("c2", "n_client", "n_lb", "HTTPS"),
        "c3": conn("c3", "n_lb", "n_gw", ""),
        "c4": conn("c4", "n_gw", "n_upload", "Upload", style="elbow"),
        "c5": conn("c5", "n_upload", "n_queue", "Events"),
        "c6": conn("c6", "n_queue", "n_worker", "Jobs"),
        "c7": conn("c7", "n_worker", "n_s3_raw", "Chunks"),
        "c8": conn("c8", "n_gw", "n_play", "Playback", style="elbow"),
        "c9": conn("c9", "n_play", "n_cache", "Cache Read", style="curved", line_style="dashed"),
        "c10": conn("c10", "n_play", "n_db", "Metadata"),
    }

    return CanvasState(schema_version=1, nodes=nodes, connectors=connectors, strokes={})


def create_url_shortener_template(actor_id: str) -> CanvasState:
    now_ms = int(time.time() * 1000)
    nodes: Dict[str, CanvasNode] = {
        "n_client": _make_node("n_client", "client", "Network", "Clients", 80, 200, actor_id, now_ms),
        "n_lb": _make_node("n_lb", "load_balancer", "Network", "Load Balancer", 280, 200, actor_id, now_ms),
        "n_svc": _make_node("n_svc", "service", "General", "URL Shortener API", 490, 200, actor_id, now_ms),
        "n_cache": _make_node("n_cache", "cache", "Data", "Redis Cache", 720, 120, actor_id, now_ms),
        "n_db": _make_node("n_db", "nosql_db", "Data", "URL Mapping DB", 720, 280, actor_id, now_ms),
    }
    connectors: Dict[str, CanvasConnector] = {
        "c1": CanvasConnector(
            id="c1",
            fromNodeId="n_client",
            toNodeId="n_lb",
            label="HTTPS",
            style="straight",
            lineStyle="solid",
            strokeWidth=2,
            color="#475569",
            arrowStart=False,
            arrowEnd=True,
            updatedAt=now_ms,
            updatedBy=actor_id,
        ),
        "c2": CanvasConnector(
            id="c2",
            fromNodeId="n_lb",
            toNodeId="n_svc",
            label="Route",
            style="straight",
            lineStyle="solid",
            strokeWidth=2,
            color="#475569",
            arrowStart=False,
            arrowEnd=True,
            updatedAt=now_ms,
            updatedBy=actor_id,
        ),
        "c3": CanvasConnector(
            id="c3",
            fromNodeId="n_svc",
            toNodeId="n_cache",
            label="Hot Redirects",
            style="curved",
            lineStyle="dashed",
            strokeWidth=2,
            color="#475569",
            arrowStart=False,
            arrowEnd=True,
            updatedAt=now_ms,
            updatedBy=actor_id,
        ),
        "c4": CanvasConnector(
            id="c4",
            fromNodeId="n_svc",
            toNodeId="n_db",
            label="Read / Write",
            style="straight",
            lineStyle="solid",
            strokeWidth=2,
            color="#475569",
            arrowStart=False,
            arrowEnd=True,
            updatedAt=now_ms,
            updatedBy=actor_id,
        ),
    }
    return CanvasState(schema_version=1, nodes=nodes, connectors=connectors, strokes={})
