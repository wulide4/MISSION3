from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SpatialLayerState:
    """Lightweight UI state for workspace spatial layers.

    The model intentionally stores presentation metadata only.  It does not
    compute GNSS metrics and does not mutate project/result data.
    """

    layer_id: str
    name: str
    visible: bool = False
    available: bool = True
    unavailable_reason: str = ""
    layer_type: str = "overlay"
    legend: list[tuple[str, str]] = field(default_factory=list)
    aggregation: str = ""
    unit: str = ""


DEFAULT_SPATIAL_LAYERS: tuple[SpatialLayerState, ...] = (
    SpatialLayerState(
        layer_id="station_distribution",
        name="测站分布",
        visible=True,
        layer_type="base",
        legend=[("#4A90C2", "普通测站")],
    ),
    SpatialLayerState(
        layer_id="station_event_risk",
        name="站点事件风险",
        visible=True,
        layer_type="base",
        legend=[("#E76F51", "站点事件"), ("#D64545", "高风险/选中")],
    ),
    SpatialLayerState(
        layer_id="regional_event",
        name="区域扰动事件",
        visible=True,
        layer_type="base",
        legend=[("#F4A261", "区域事件简化范围")],
    ),
    SpatialLayerState(
        layer_id="roti_station_stat",
        name="ROTI 测站统计",
        visible=False,
        layer_type="station_stat",
        aggregation="P95",
        unit="TECU/min",
        legend=[("#3B82F6", "低"), ("#F4A261", "中"), ("#D64545", "高")],
    ),
    SpatialLayerState(
        layer_id="observation_support",
        name="观测支持度",
        visible=False,
        layer_type="station_support",
        aggregation="站点级",
        unit="文件/结果",
        legend=[("#2BB673", "数据支持较好")],
    ),
    SpatialLayerState(
        layer_id="dixsg_grid",
        name="DIXSG 网格",
        visible=False,
        layer_type="grid",
        aggregation="全日最大值",
        unit="index",
        legend=[("#FFD580", "低 DIXSG"), ("#F4A261", "中 DIXSG"), ("#D64545", "高 DIXSG")],
    ),
    SpatialLayerState(
        layer_id="ipp_points",
        name="IPP 覆盖点",
        visible=False,
        layer_type="points",
        aggregation="均匀抽样",
        unit="lon/lat",
        legend=[("#38BDF8", "IPP 覆盖点")],
    ),
)


def default_spatial_layer_states() -> dict[str, SpatialLayerState]:
    return {
        layer.layer_id: SpatialLayerState(
            layer_id=layer.layer_id,
            name=layer.name,
            visible=layer.visible,
            available=layer.available,
            unavailable_reason=layer.unavailable_reason,
            layer_type=layer.layer_type,
            legend=list(layer.legend),
            aggregation=layer.aggregation,
            unit=layer.unit,
        )
        for layer in DEFAULT_SPATIAL_LAYERS
    }
