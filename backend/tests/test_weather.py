from app.services import weather
from conftest import API, add_land, register


def raw_forecast(rain=(0, 0, 0, 0, 0, 0, 0), tmax=(30,) * 7, tmin=(20,) * 7, wind=(8,) * 7, gust=(15,) * 7,
                 rh_hourly=60, t_hourly=22, et0=(5,) * 7, prob=(10,) * 7):
    days = [f"2026-10-{10 + i:02d}" for i in range(7)]
    return {
        "current": {"time": "2026-10-10T09:00", "temperature_2m": 28, "relative_humidity_2m": 60, "apparent_temperature": 29,
                    "precipitation": 0, "weather_code": 1, "wind_speed_10m": 6},
        "hourly": {"temperature_2m": [t_hourly] * 168, "relative_humidity_2m": [rh_hourly] * 168, "precipitation": [0] * 168},
        "daily": {"time": days, "weather_code": [1] * 7, "temperature_2m_max": list(tmax), "temperature_2m_min": list(tmin),
                  "precipitation_sum": list(rain), "precipitation_probability_max": list(prob), "wind_speed_10m_max": list(wind),
                  "wind_gusts_10m_max": list(gust), "relative_humidity_2m_mean": [60] * 7, "et0_fao_evapotranspiration": list(et0)},
    }


def titles(report):
    return {a["title"] for a in report["alerts"]}


def test_imd_rain_thresholds():
    r = weather.build_report(raw_forecast(rain=(70, 120, 210, 0, 0, 0, 0)), "Test")
    assert {"Heavy rain", "Very heavy rain", "Extremely heavy rain"} <= titles(r)
    r = weather.build_report(raw_forecast(rain=(64, 0, 0, 0, 0, 0, 0)), "Test")
    assert "Heavy rain" not in titles(r)


def test_heat_cold_wind_and_dry_spell():
    r = weather.build_report(raw_forecast(tmax=(41, 46, 30, 30, 30, 30, 30), tmin=(4, 1, 20, 20, 20, 20, 20), gust=(45, 65, 10, 10, 10, 10, 10)), "Test")
    assert {"Heat stress", "Extreme heat", "Cold stress", "Frost risk", "Strong wind", "Gale-force wind", "Dry spell"} <= titles(r)


def test_spray_windows():
    r = weather.build_report(raw_forecast(rain=(0, 0, 8, 0, 0, 0, 0), wind=(8, 20, 8, 8, 8, 8, 8)), "Test")
    sw = r["spray_windows"]
    assert sw[0]["suitable"] is True
    assert sw[1]["suitable"] is False and any("wind" in x for x in sw[1]["reasons"])
    assert sw[2]["suitable"] is False


def test_disease_risk_humid_vs_dry():
    humid = {x["group"]: x["risk"] for x in weather.build_report(raw_forecast(rh_hourly=96, t_hourly=20, rain=(12, 10, 5, 0, 0, 0, 0)), "T")["disease_risk"]}
    assert humid["late_blight"] == "high" and humid["fungal_leaf"] == "high" and humid["rust"] == "high"
    dry = {x["group"]: x["risk"] for x in weather.build_report(raw_forecast(rh_hourly=40, t_hourly=30), "T")["disease_risk"]}
    assert dry["late_blight"] == "low" and dry["viral_vectors"] == "high"


def test_irrigation_water_balance():
    dry = weather.irrigation_advice(weather._daily_rows(raw_forecast(et0=(8,) * 7)), "wheat", "flowering", "sandy", "rainfed")
    assert dry["status"] == "irrigate" and dry["deficit_mm"] == round(1.1 * 24, 1) and "rainfed" in dry["advice"]
    wet = weather.irrigation_advice(weather._daily_rows(raw_forecast(rain=(30, 20, 10, 0, 0, 0, 0))), "wheat", "vegetative", "loamy", "canal")
    assert wet["status"] == "skip"
    rice = weather.irrigation_advice(weather._daily_rows(raw_forecast()), "rice", "vegetative", "clay", "canal")
    assert rice["status"] == "maintain"


def test_weather_endpoint_fails_gracefully_offline(client):
    r = client.get(f"{API}/weather/report", params={"city": "Pune"})
    assert r.status_code == 503 and "not available" in r.json()["detail"] and "OFFLINE_MODE" not in r.json()["detail"]
    assert client.get(f"{API}/weather/report").status_code == 422
    assert client.get(f"{API}/weather/report", params={"city": "Pune", "stage": "bogus"}).status_code == 422


def test_weather_endpoint_with_stubbed_api(client, monkeypatch):
    monkeypatch.setattr(weather, "fetch_forecast", lambda lat, lon: raw_forecast(rain=(80, 0, 0, 0, 0, 0, 0)))
    farmer = register(client)
    land = add_land(client, farmer, latitude=18.52, longitude=73.86, soil_type="sandy")
    r = client.get(f"{API}/weather/report", params={"land_id": land["land_id"], "crop": "wheat", "stage": "vegetative"}, headers=farmer["headers"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert "Heavy rain" in titles(body) and body["irrigation"]["crop"] == "wheat"
    assert "basis" not in body and "source" not in body and "kc" not in body["irrigation"]
    other = register(client)
    assert client.get(f"{API}/weather/report", params={"land_id": land["land_id"]}, headers=other["headers"]).status_code == 404
