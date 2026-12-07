"""Open-Meteo tools for Japan travel planning."""
import json
from datetime import date, timedelta, datetime
from zoneinfo import ZoneInfo
import requests
import numpy as np
from agents import function_tool

GEOCODING_URL = 'https://geocoding-api.open-meteo.com/v1/search'
ARCHIVE_URL = 'https://archive-api.open-meteo.com/v1/archive'
FORECAST_URL = 'https://api.open-meteo.com/v1/forecast'
TIMEZONE = 'Asia/Tokyo'
HISTORICAL_FIELDS = [
    'temperature_2m_mean', 'temperature_2m_max', 'temperature_2m_min',
    'apparent_temperature_max', 'precipitation_sum', 'rain_sum',
    'snowfall_sum', 'precipitation_hours', 'sunshine_duration', 'wind_speed_10m_max',
]
FORECAST_FIELDS = [
    'temperature_2m_max', 'temperature_2m_min', 'apparent_temperature_max',
    'precipitation_probability_max', 'precipitation_sum', 'sunshine_duration', 'weather_code',
]


def _json(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False)


def _request(url, params):
    response = requests.get(url, params=params, timeout=45)
    response.raise_for_status()
    data = response.json()
    if data.get('error'):
        raise ValueError(data.get('reason', 'Open-Meteo error'))
    return data


def _today():
    return datetime.now(ZoneInfo(TIMEZONE)).date()


def _validate(latitude, longitude, start_date, end_date, max_days):
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError('Invalid latitude or longitude.')
    start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    days = (end - start).days + 1
    if not 1 <= days <= max_days:
        raise ValueError(f'Date range must contain 1 to {max_days} days.')
    return start, end


def _dates(start, end):
    return [start + timedelta(days=i) for i in range((end-start).days+1)]


def _rows(data, fields):
    daily = data['daily']
    times = daily['time']
    if any(len(daily[f]) != len(times) for f in fields):
        raise ValueError('Inconsistent daily data lengths.')
    rows = []
    for i, day in enumerate(times):
        row = {'date': day}
        for field in fields:
            value = daily[field][i]
            if field == 'sunshine_duration':
                row['sunshine_hours'] = None if value is None else round(value/3600, 3)
            else:
                row[field] = value
        rows.append(row)
    return rows


def _values(rows, field):
    return np.array([r[field] for r in rows if r.get(field) is not None and np.isfinite(r[field])], dtype=float)


def _mean(rows, field):
    a = _values(rows, field)
    return round(float(a.mean()), 2) if a.size else None


def _frequency(rows, field, threshold):
    a = _values(rows, field)
    return {'percent': round(float((a >= threshold).mean()*100), 2) if a.size else None,
            'valid_days': int(a.size), 'event_days': int((a >= threshold).sum())}


def _distribution(rows, field):
    a = _values(rows, field)
    if not a.size:
        return {'valid_days': 0, 'mean': None, 'std': None, 'p10': None, 'median': None, 'p90': None}
    return {'valid_days': int(a.size), 'mean': round(float(a.mean()), 2),
            'std': round(float(a.std()), 2), 'p10': round(float(np.percentile(a, 10)), 2),
            'median': round(float(np.median(a)), 2), 'p90': round(float(np.percentile(a, 90)), 2)}


def _summary(rows, detailed=False):
    result = {
        'sample_days': len(rows),
        'mean_temperature_c': _mean(rows, 'temperature_2m_mean'),
        'mean_daily_high_c': _mean(rows, 'temperature_2m_max'),
        'mean_daily_low_c': _mean(rows, 'temperature_2m_min'),
        'mean_apparent_high_c': _mean(rows, 'apparent_temperature_max'),
        'rain_day_frequency_ge_1mm': _frequency(rows, 'rain_sum', 1),
        'precipitation_day_frequency_ge_1mm': _frequency(rows, 'precipitation_sum', 1),
        'snow_day_frequency_ge_0_1cm': _frequency(rows, 'snowfall_sum', .1),
        'mean_daily_rain_mm': _mean(rows, 'rain_sum'),
        'mean_daily_precipitation_mm': _mean(rows, 'precipitation_sum'),
        'mean_daily_precipitation_hours': _mean(rows, 'precipitation_hours'),
        'mean_daily_sunshine_hours': _mean(rows, 'sunshine_hours'),
        'mean_daily_max_wind_kmh': _mean(rows, 'wind_speed_10m_max'),
    }
    if detailed:
        result['temperature_distributions_c'] = {f: _distribution(rows, f) for f in HISTORICAL_FIELDS[:3]}
        result['valid_days_by_variable'] = {f: int(_values(rows, f).size) for f in HISTORICAL_FIELDS if f != 'sunshine_duration'}
        result['valid_days_by_variable']['sunshine_hours'] = int(_values(rows, 'sunshine_hours').size)
    return result


@function_tool
def get_location_coordinates(location: str) -> str:
    """Search for geographic coordinates of locations in Japan.

    Use English names or romanized Japanese place names when calling this tool.
    Translate Chinese or Japanese input to an English or romanized name first.
    If no suitable result is found, try alternative spellings or official
    municipality names. Retry at most twice before considering another source.
    Select the appropriate result based on the user's travel context, prefecture,
    municipality and elevation rather than automatically selecting the first result.
    If using a nearby location as a substitute, clearly disclose this approximation.
    Do not invent coordinates if no suitable result is found.

    Args:
        location: English or romanized Japanese place name to search.
    """
    try:
        data = _request(GEOCODING_URL, {'name': location, 'count': 5, 'language': 'en', 'countryCode': 'JP'})
        keys = ['id', 'name', 'latitude', 'longitude', 'elevation', 'feature_code', 'admin1', 'admin2', 'admin3', 'timezone']
        candidates = [{k: r[k] for k in keys if k in r} for r in data.get('results', []) if r.get('country_code') == 'JP']
        return _json({'query': location, 'candidates': candidates, 'note': 'Choose by context, not result order.' if candidates else 'No match. Try an English/romanized or municipality name.'})
    except (requests.RequestException, ValueError, KeyError) as exc:
        return _json({'error': str(exc), 'source': 'Open-Meteo geocoding'})


@function_tool
def analyze_historical_weather(latitude: float, longitude: float, start_date: str, end_date: str, years: int = 10, include_daily: bool = False) -> str:
    """Analyze historical weather for equivalent calendar dates in completed past years.

    Use for seasonal travel planning beyond the forecast horizon, not as a future
    weather prediction. Reuse verified coordinates. Returns aggregate statistics;
    request daily summaries only when comparing individual dates or building a calendar.
    Frequencies are observed historical proportions, not forecast probabilities.

    Args:
        latitude: Verified latitude of the destination.
        longitude: Verified longitude of the destination.
        start_date: First travel date, YYYY-MM-DD.
        end_date: Last travel date, YYYY-MM-DD (inclusive, up to 92 days).
        years: Number of completed historical seasons, 1 to 10 (default 10).
        include_daily: Include statistics for each calendar date (default false).
    """
    try:
        start, end = _validate(latitude, longitude, start_date, end_date, 92)
        if not 1 <= years <= 10:
            raise ValueError('years must be between 1 and 10.')
        target = _dates(start, end)
        year_span = end.year - start.year
        last_start_year = min(_today().year, start.year) - 1 - year_span
        reference_years = list(range(last_start_year-years+1, last_start_year+1))
        expected = {}
        skipped = 0
        for year in reference_years:
            for day in target:
                try:
                    historical = day.replace(year=year + day.year-start.year)
                except ValueError:  # Feb 29 in non-leap years
                    skipped += 1
                    continue
                expected[historical.isoformat()] = day.isoformat()
        if not expected:
            raise ValueError('No valid historical dates for this range.')
        data = _request(ARCHIVE_URL, {'latitude': latitude, 'longitude': longitude,
            'start_date': min(expected), 'end_date': max(expected), 'timezone': TIMEZONE,
            'models': 'era5', 'daily': ','.join(HISTORICAL_FIELDS)})
        rows = [r for r in _rows(data, HISTORICAL_FIELDS) if r['date'] in expected]
        if not rows:
            raise ValueError('No historical daily data returned.')
        result = {'source': 'Open-Meteo Historical Weather API', 'model': 'ERA5 reanalysis',
            'data_type': 'historical_calendar_date_statistics_not_forecast',
            'requested_location': {'latitude': latitude, 'longitude': longitude},
            'grid_location': {k: data.get(k) for k in ('latitude','longitude','elevation')},
            'target_start_date': start_date, 'target_end_date': end_date,
            'reference_season_start_years': reference_years,
            'historical_start_date': min(expected), 'historical_end_date': max(expected),
            'expected_sample_days': len(expected), 'returned_sample_days': len(rows),
            'skipped_nonexistent_leap_days': skipped,
            'period_summary': _summary(rows, detailed=True),
            'notes': ['Missing values are excluded per variable, not treated as zero.',
                      'Daily frequencies describe historical samples, not future probabilities.',
                      'ERA5 represents a grid area, not a specific street or attraction.']}
        if include_daily:
            grouped = {}
            for row in rows:
                grouped.setdefault(expected[row['date']], []).append(row)
            result['daily_summary'] = [{'target_date': day.isoformat(), **_summary(grouped.get(day.isoformat(), []))} for day in target]
        return _json(result)
    except (requests.RequestException, ValueError, KeyError, OverflowError) as exc:
        return _json({'error': str(exc), 'source': 'Open-Meteo historical weather'})


@function_tool
def get_weather_forecast(latitude: float, longitude: float, start_date: str, end_date: str) -> str:
    """Get daily weather forecasts for dates within the next 14 days including today in Japan.

    Use for imminent trips only. For dates outside the forecast window, use
    historical weather statistics instead. Later forecasts are less certain.
    Daily maximum precipitation probability is the maximum hourly probability,
    not the probability of any precipitation occurring during the whole day.

    Args:
        latitude: Verified latitude of the destination.
        longitude: Verified longitude of the destination.
        start_date: First forecast date, YYYY-MM-DD.
        end_date: Last forecast date, YYYY-MM-DD inclusive.
    """
    try:
        start, end = _validate(latitude, longitude, start_date, end_date, 14)
        today = _today()
        if start < today or end > today + timedelta(days=13):
            raise ValueError(f'Forecast window is {today} through {today + timedelta(days=13)}. Use historical statistics for future dates beyond this window.')
        data = _request(FORECAST_URL, {'latitude': latitude, 'longitude': longitude,
            'timezone': TIMEZONE, 'start_date': start_date, 'end_date': end_date,
            'daily': ','.join(FORECAST_FIELDS)})
        return _json({'source': 'Open-Meteo Forecast API', 'data_type': 'forecast',
            'retrieved_at': datetime.now(ZoneInfo(TIMEZONE)).isoformat(),
            'grid_location': {k: data.get(k) for k in ('latitude','longitude','elevation')},
            'daily': _rows(data, FORECAST_FIELDS),
            'units': {'temperature': 'C', 'precipitation_sum': 'mm', 'sunshine_hours': 'h', 'precipitation_probability_max': '%', 'weather_code': 'WMO'},
            'note': 'Forecast uncertainty increases with lead time.'})
    except (requests.RequestException, ValueError, KeyError) as exc:
        return _json({'error': str(exc), 'source': 'Open-Meteo forecast'})
