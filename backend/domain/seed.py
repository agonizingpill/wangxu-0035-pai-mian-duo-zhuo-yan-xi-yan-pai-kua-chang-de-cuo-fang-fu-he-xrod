"""Prepare the Dongyuan twin halls and previous fictional banquet announcements."""

HISTORICAL_ANNOUNCEMENTS = {
    "JADE": (
        "迎宾主桌婚礼证婚长辈亲友迎宾主桌前列",
        "婚礼证婚长辈进场，安排迎宾主桌与亲友长辈",
        "本轮迎宾主桌由证婚代表、长辈亲友共同入席",
        "婚礼迎宾仪式的主桌代表和证婚老师在前排",
    ),
    "PINE": (
        "志愿后勤工具台服务伙伴补给协作者",
        "服务伙伴和志愿组在后勤工具台领取补给牌",
        "后台补给、志愿后勤和工具台协调人先入席",
        "宴席后勤支持的器材志愿代表与服务伙伴先到",
    ),
}


def seed(conn):
    conn.execute(
        """
        INSERT INTO banquet_events(code,host_team,service_on)
        VALUES ('DY-EVENING','东园宴务两厅值班组','2026-11-28') ON CONFLICT(code) DO NOTHING
        """
    )
    conn.execute(
        """
        INSERT INTO dining_halls(code,event,hall_name) VALUES
           ('JADE','DY-EVENING','青玉厅'),('PINE','DY-EVENING','松宴厅') ON CONFLICT(code) DO NOTHING
        """
    )
    with conn.cursor() as cursor:
        for hall, examples in HISTORICAL_ANNOUNCEMENTS.items():
            cursor.executemany(
                """
                INSERT INTO seat_spots(hall,seat,table_name) VALUES (%s,%s,%s) ON CONFLICT(hall,seat) DO NOTHING
                """, [(hall, seat, "前排 A 桌" if seat.startswith("A") else "侧厅 B 桌")
                      for seat in ("A-01", "A-02", "B-01")],
            )
            cursor.executemany(
                """
                INSERT INTO announcement_examples(reference,hall,dispatch_text)
                VALUES (%s,%s,%s) ON CONFLICT(reference) DO NOTHING
                """, [(f"{hall}-NOTE-{idx}", hall, text) for idx, text in enumerate(examples, 1)],
            )
