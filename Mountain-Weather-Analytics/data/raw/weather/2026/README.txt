2026 OUT-OF-TIME TEST DATA

Put exactly one original Kazhydromet daily Excel export for each variable group in this folder:
  dd_air*.xlsx       (Сред, Макс, Мин)
  humidity_dd*.xlsx  (Сред, Мин)
  atm_dd*.xlsx       (На ур.станц., На ур.моря)
  wind_dd*.xlsx      (Сред, Макс. из 8 срок, Абс.макс.)
  rrr_dd*.xlsx       (Сумма)
  snow_dd*.xlsx      (Ст.покр., Высота,см)

Each workbook must contain the same source identifier columns: Станция and Дата.
Use the same seven stations as the training data; Assy is ignored. Daily rows after the current date are discarded.
Do not rename source columns. Do not edit the 2020-2025 source files.

Alternatively, you may put a merged cleaned_weather_2026.csv here with at least
station_id,date,air_temp_mean_c,pressure_station_hpa,humidity_mean_pct,wind_mean_ms.
