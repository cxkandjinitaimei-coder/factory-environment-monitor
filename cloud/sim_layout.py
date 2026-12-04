"""整厂仿真设备台账，模拟器和上位机共享车间、测点名称。"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Zone:
    code: str
    name: str
    heat: float = 0.0
    dust_factor: float = 1.0


@dataclass(frozen=True)
class Workshop:
    code: str
    name: str
    temperature: float
    humidity: float
    dust: float
    zones: tuple[Zone, ...]

    def device_id(self, zone: str) -> str:
        return f"{self.code}-{zone}"


WORKSHOPS = (
    Workshop("sim-01-machining", "机加工车间", 24.1, 49.0, 37.0, (
        Zone("feed", "进料区", -0.4, 0.7),
        Zone("cut", "切削线", 1.6, 1.15),
        Zone("grind", "打磨工位", 2.0, 1.55),
        Zone("exhaust", "排风口", -0.9, 0.65),
    )),
    Workshop("sim-02-assembly", "装配车间", 23.3, 52.0, 17.0, (
        Zone("line-a", "A 装配线", 0.5),
        Zone("line-b", "B 装配线", 0.9),
        Zone("inspection", "质检台", -0.5, 0.6),
    )),
    Workshop("sim-03-packaging", "包装车间", 23.9, 51.0, 22.5, (
        Zone("seal", "封装工位", 0.7),
        Zone("buffer", "周转区", -0.5, 0.85),
        Zone("dispatch", "出货区", -0.8, 1.13),
    )),
    Workshop("sim-04-warehouse", "原料仓库", 21.0, 57.5, 14.0, (
        Zone("dock", "收货口", 0.4, 1.15),
        Zone("rack", "货架区", -0.7, 0.65),
    )),
)

WORKSHOP_LABELS = {shop.code: shop.name for shop in WORKSHOPS}
POINTS = {
    shop.device_id(zone.code): (zone.name, "sensor")
    for shop in WORKSHOPS
    for zone in shop.zones
}
POINTS.update({shop.device_id("gate"): ("门禁出入口", "gate") for shop in WORKSHOPS})
