#!/usr/bin/env python3
"""
云端生成上海天气 Kindle 横屏灰度 PNG（1072x1448，逆时针旋转 90°，图片左端在 Kindle 下侧）。
用于 GitHub Actions 定时运行，无需 API Key（数据源：Open-Meteo）。
"""
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from PIL import Image, ImageDraw, ImageFont

CITY = "上海"
LAT, LON = 31.2304, 121.4737
W, H = 1072, 1448  # 物理竖屏尺寸（Kindle Paperwhite 3/4/5）

WMO = {
    0: "晴", 1: "晴间多云", 2: "多云", 3: "阴", 45: "雾", 48: "冻雾",
    51: "小毛毛雨", 53: "毛毛雨", 55: "大毛毛雨", 56: "冻毛毛雨", 57: "冻毛毛雨",
    61: "小雨", 63: "中雨", 65: "大雨", 66: "冻雨", 67: "冻雨",
    71: "小雪", 73: "中雪", 75: "大雪", 77: "雪粒",
    80: "小阵雨", 81: "阵雨", 82: "强阵雨", 85: "小阵雪", 86: "大阵雪",
    95: "雷阵雨", 96: "雷阵雨伴冰雹", 99: "强雷阵雨伴冰雹",
}
WEEK = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

FONT_REGULAR_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/System/Library/Fonts/PingFang.ttc",
]
FONT_BOLD_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/System/Library/Fonts/PingFang.ttc",
]


def find_font(bold=False):
    candidates = FONT_BOLD_CANDIDATES if bold else FONT_REGULAR_CANDIDATES
    for path in candidates:
        if os.path.exists(path):
            return path
    raise FileNotFoundError(f"未找到中文字体，请安装 fonts-noto-cjk: {candidates}")


def load_font(size, bold=False):
    path = find_font(bold)
    # NotoSansCJK .ttc 中 index=2 通常是 SC（简体中文），若失败回退 index=0
    if "NotoSansCJK" in path:
        for idx in (2, 0):
            try:
                return ImageFont.truetype(path, int(round(size)), index=idx)
            except Exception:
                pass
    if "PingFang" in path:
        idx = 8 if bold else 2
        try:
            return ImageFont.truetype(path, int(round(size)), index=idx)
            except Exception:
                pass
    return ImageFont.truetype(path, int(round(size)))


def fetch_weather():
    params = urllib.parse.urlencode({
        "latitude": LAT,
        "longitude": LON,
        "timezone": "Asia/Shanghai",
        "forecast_days": 6,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,uv_index_max,wind_speed_10m_max",
    })
    url = f"https://api.open-meteo.com/v1/forecast?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "kindle-weather/1.0"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


def build_view_model(w):
    c, d = w["current"], w["daily"]
    today_rain = int(d["precipitation_probability_max"][0] or 0)
    tmax = round(float(d["temperature_2m_max"][0]))
    tmin = round(float(d["temperature_2m_min"][0]))
    uv = float(d["uv_index_max"][0] or 0)
    today_code = int(d["weather_code"][0])

    tips = []
    if today_rain >= 50 or today_code in {51, 53, 55, 61, 63, 65, 80, 81, 82, 95, 96, 99}:
        tips.append("带伞")
    if tmin <= 5:
        tips.append("注意保暖")
    if tmax >= 32:
        tips.append("较热")
    if uv >= 6:
        tips.append("注意防晒")
    if tmax - tmin >= 10:
        tips.append("早晚温差大")

    dt = datetime.fromisoformat(c["time"])
    days = []
    for i in range(1, 6):
        dd = datetime.fromisoformat(d["time"][i])
        days.append({
            "label": "明天" if i == 1 else WEEK[dd.weekday()],
            "text": WMO.get(int(d["weather_code"][i]), "未知"),
            "min": round(float(d["temperature_2m_min"][i])),
            "max": round(float(d["temperature_2m_max"][i])),
            "rain": int(d["precipitation_probability_max"][i] or 0),
        })

    return {
        "city": CITY,
        "date": f"{dt.month}月{dt.day}日 {WEEK[dt.weekday()]}",
        "now_temp": round(float(c["temperature_2m"])),
        "now_feels": round(float(c["apparent_temperature"])),
        "now_humidity": round(float(c["relative_humidity_2m"])),
        "now_wind": round(float(c["wind_speed_10m"])),
        "now_text": WMO.get(int(c["weather_code"]), "未知"),
        "today_text": WMO.get(today_code, "未知"),
        "today_min": tmin,
        "today_max": tmax,
        "today_rain": today_rain,
        "today_uv": round(uv),
        "tips": tips,
        "days": days,
        "updated": c["time"].replace("T", " ")[5:],
    }


def render_png(data, out_path, width=W, height=H):
    # 先在横屏画布 LW(=height) x LH(=width) 上绘制，最后逆时针旋转 90° 输出物理竖屏 width x height
    LW, LH = height, width
    SX, SY = LW / 800.0, LH / 600.0
    S = min(SX, SY)

    img = Image.new("L", (LW, LH), 255)
    draw = ImageDraw.Draw(img)

    def gray(v):
        return max(0, min(255, int(round(v * 255))))

    def text(s, x, y, size, bold=False, align="l", shade=0.0):
        f = load_font(size * S, bold)
        s = str(s)
        bbox = draw.textbbox((0, 0), s, font=f)
        tw = bbox[2] - bbox[0]
        px = x * SX
        if align == "r":
            px -= tw
        elif align == "c":
            px -= tw / 2.0
        # 抵消字形顶部留白，使视觉顶边对齐 y * SY
        py = y * SY - bbox[1]
        draw.text((px, py), s, fill=gray(shade), font=f)

    def rect(x, y, w, h, shade=0.0):
        draw.rectangle(
            [x * SX, y * SY, (x + w) * SX, (y + h) * SY],
            fill=gray(shade),
        )

    def hline(y, x1, x2, thickness, shade=0.0):
        rect(x1, y, x2 - x1, thickness, shade)

    def vline(x, y1, y2, thickness, shade=0.0):
        rect(x, y1, thickness, y2 - y1, shade)

    M = 30
    LEFT_R = 384
    RIGHT_L = 418

    # 顶部：城市 + 日期
    text(data["city"], M, 20, 42, True, "l")
    text(data["date"], 800 - M, 32, 26, False, "r", 0.15)
    hline(78, M, 800 - M, 3)

    # 左栏：当前温度 + 指标
    temp_str = f"{data['now_temp']}°"
    temp_size = 108 if len(temp_str) >= 4 else (132 if len(temp_str) == 3 else 152)
    info_size = 22 if len(temp_str) >= 4 else 24
    text(temp_str, M - 4, 96, temp_size, True, "l")
    text(f"体感 {data['now_feels']}°", LEFT_R, 108, info_size, False, "r", 0.15)
    text(f"湿度 {data['now_humidity']}%", LEFT_R, 146, info_size, False, "r", 0.15)
    text(f"风速 {data['now_wind']} km/h", LEFT_R, 184, info_size, False, "r", 0.15)

    # 当前天气 + 今日温差
    now_size = 30 if len(str(data["now_text"])) > 4 else 40
    text(data["now_text"], M, 256, now_size, True, "l")
    text(f"{data['today_min']}° ~ {data['today_max']}°", LEFT_R, 263, 32, True, "r")

    hline(322, M, LEFT_R, 1.5, 0.5)

    # 今日详情
    text(f"今日  {data['today_text']}", M, 340, 26, True, "l")
    text(f"降水概率 {data['today_rain']}%    紫外线 {data['today_uv']}", M, 386, 23, False, "l", 0.2)

    # 提示条
    if data["tips"]:
        tip_y, tip_h = 446, 58
        rect(M, tip_y, LEFT_R - M, tip_h, 0.0)
        tip_str = "  ·  ".join(data["tips"])
        tip_size = 21 if len(tip_str) > 12 else 25
        text(tip_str, (M + LEFT_R) / 2.0, tip_y + (tip_h - tip_size) / 2.0, tip_size, True, "c", 1.0)

    # 中间竖线
    vline(401, 92, 546, 1.5, 0.65)

    # 右栏：未来 5 天预报
    text("未来 5 天", RIGHT_L, 90, 19, False, "l", 0.35)
    row_h, y = 85, 122
    for i, d in enumerate(data["days"]):
        text(d["label"], RIGHT_L, y + 8, 29, True, "l")
        text(f"降水 {d['rain']}%", RIGHT_L, y + 48, 19, False, "l", 0.3)
        d_size = 21 if len(str(d["text"])) > 4 else 26
        text(d["text"], RIGHT_L + 102, y + 24, d_size, False, "l")
        text(f"{d['min']}° ~ {d['max']}°", 800 - M, y + 22, 29, True, "r")
        if i < len(data["days"]) - 1:
            hline(y + row_h - 4, RIGHT_L, 800 - M, 1, 0.78)
        y += row_h

    # 页脚
    text(f"更新于 {data['updated']}  ·  数据: Open-Meteo", 400, 560, 16, False, "c", 0.45)

    # 逆时针旋转 90°：横屏左端落到 Kindle 下侧
    out_img = img.rotate(90, expand=True)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    out_img.save(out_path, format="PNG", optimize=True)
    print(f"Generated {out_path} ({out_img.size[0]}x{out_img.size[1]}, mode={out_img.mode})")


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "docs/weather.png"
    vm = build_view_model(fetch_weather())
    render_png(vm, out)
