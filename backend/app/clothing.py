"""예보 값으로 만드는 복장/바람 팁 (규칙 기반)."""


def clothing_tips(temp_c: float | None, wind_ms: float | None, humidity: float | None = None) -> list[str]:
    tips: list[str] = []
    if temp_c is not None:
        # 일몰 후 기온은 더 떨어지므로 예보 기온보다 한 단계 따뜻하게 안내
        if temp_c <= 0:
            tips.append("영하권이에요. 패딩·장갑·목도리를 챙기세요.")
        elif temp_c <= 8:
            tips.append("쌀쌀해요. 두꺼운 외투와 핫팩을 추천해요.")
        elif temp_c <= 16:
            tips.append("해가 지면 더 쌀쌀해져요. 가벼운 외투를 챙기세요.")
        elif temp_c <= 24:
            tips.append("선선한 날씨예요. 얇은 겉옷 하나면 충분해요.")
        else:
            tips.append("더워요. 물과 모기 기피제를 챙기세요.")
    if wind_ms is not None:
        if wind_ms >= 9:
            tips.append("바람이 매우 강해요. 삼각대는 낮게 고정하세요.")
        elif wind_ms >= 5:
            tips.append("바람이 강한 편이에요. 체감온도가 낮아질 수 있어요.")
    if humidity is not None and humidity >= 85:
        tips.append("습도가 높아 렌즈에 김이 서릴 수 있어요.")
    return tips
