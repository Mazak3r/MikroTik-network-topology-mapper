from pydantic import BaseModel
from typing import Optional, List


class RouterIn(BaseModel):
    host: str
    community: str = "public"
    connecting_iface: Optional[str] = None


class RouterOut(BaseModel):
    host: str
    hostname: str
    connecting_iface: Optional[str]


class LinkOut(BaseModel):
    id: str
    name: str
    subnet: str
    a_host: str
    a_hostname: str
    a_iface: str
    a_ip: str
    b_host: str
    b_hostname: str
    b_iface: str
    b_ip: str
    a_rx: float
    a_tx: float
    b_rx: float
    b_tx: float
    link_rx: float
    link_tx: float
    is_rt1_link: bool
    updated_at: float


class NodeOut(BaseModel):
    id: str                    # stable: host IP
    label: str                 # hostname or IP
    ip: str
    kind: str                  # "router" | "switch" | "internet" | "unknown"
    iface_count: int
    connecting_iface: Optional[str]
    health: str = "unknown"
    mac: Optional[str] = None
    vendor: Optional[str] = None

class EdgeOut(BaseModel):
    id: str
    source: str
    target: str
    subnet: str
    a_hostname: Optional[str] = None
    b_hostname: Optional[str] = None
    a_iface: str
    b_iface: str
    a_ip: str
    b_ip: str
    a_rx: float = 0.0
    a_tx: float = 0.0
    b_rx: float = 0.0
    b_tx: float = 0.0
    link_rx: float = 0.0
    link_tx: float = 0.0
    status: str = "unknown"
    a_iface_comment: Optional[str] = ""
    b_iface_comment: Optional[str] = ""
    health: str = "unknown"
    ping_a_ms: Optional[float] = None
    ping_b_ms: Optional[float] = None
    is_radio: bool = False
    ap_mac: Optional[str] = None
    ap_ip: Optional[str] = None
    ap_label: Optional[str] = None
    ap_vendor: Optional[str] = None

class TopologyOut(BaseModel):
    nodes: List[NodeOut]
    edges: List[EdgeOut]
    generated_at: float
