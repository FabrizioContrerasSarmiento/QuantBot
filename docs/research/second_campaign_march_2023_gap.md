# Verificación acotada del gap BTCUSDT Spot 1h, 24 de marzo de 2023

**Estado de la investigación original:** bloqueo de datos confirmado. La exclusión documental propuesta abajo fue autorizada posteriormente y quedó aplicada al [protocolo revisado](second_campaign_protocol.md) y sólo a las dos configuraciones de desarrollo 1h. Esta nota conserva la evidencia que motivó el cambio. No se ejecutaron estrategias ni se consultó el holdout desde `2026-07-01T00:00:00Z`.

## Fuentes oficiales contrastadas

- Mensual Binance Spot `BTCUSDT-1h-2023-03.zip`, [origen](https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/1h/BTCUSDT-1h-2023-03.zip), SHA-256 `7f2afb8e0179a57ac31eab5205660298ba5eb77039ac2e21aef9b715ff3d06ce`, conforme a su `.CHECKSUM`. Sigue en `/workspace/quantbot-second-campaign-data/quarantine/` sin alteraciones.
- Diario Binance Spot `BTCUSDT-1h-2023-03-24.zip`, [origen](https://data.binance.vision/data/spot/daily/klines/BTCUSDT/1h/BTCUSDT-1h-2023-03-24.zip), SHA-256 `ea9d94f28a39ad8029c9c2863cbb7769137188edd957fea35d0313ae4183561f`, conforme a su [`.CHECKSUM`](https://data.binance.vision/data/spot/daily/klines/BTCUSDT/1h/BTCUSDT-1h-2023-03-24.zip.CHECKSUM). ZIP y checksum quedaron en `/workspace/quantbot-second-campaign-data/daily-alternatives/`.
- La [API pública de datos de Binance](https://data-api.binance.vision/api/v3/klines) se consultó sólo para BTCUSDT 1h del `2023-03-24`, sin solicitar resultados de estrategia.

El diario contiene 23 filas de 12 columnas, con timestamps en milisegundos, sin duplicados y con OHLCV no negativo y máximos/mínimos coherentes. **Las 23 filas coinciden en todas sus columnas con las del mismo día en el mensual**. La API devolvió también 23 filas; sus timestamps y OHLCV coinciden con el diario. En las tres fuentes falta la apertura `2023-03-24T13:00:00Z`; la vela de `12:00Z` cierra a `12:39:41.646Z`, frente al cierre regular `12:59:59.999Z`, y la siguiente abre a `14:00Z`. El importador actual rechaza el mensual con `historical candle has a malformed close time`; reemplazar ese día por el diario idéntico conservaría el mismo defecto. No existe una serie 1h íntegra en las fuentes oficiales comprobadas.

El manifiesto previo registra 40 meses 1h válidos y el mes de marzo en cuarentena: **29.927 filas observadas frente a 29.928 previstas** entre enero de 2023 y mayo de 2026. Los 41 meses 4h pasan la validación con **7.482 filas**. No se cambió el manifiesto original: describe fielmente los ZIP mensuales.

## Alternativa documental posteriormente autorizada

Excluir enero–marzo de 2023 **sólo del desarrollo 1h**: fijar `start=2023-04-01T00:00:00Z` y `limit=15384` en las configuraciones de desarrollo 1h medias y Donchian; conservar su `end=2024-12-31T23:59:59.999Z`, entrenamiento de 2.000 velas, prueba de 516, parámetros y costos. La importación 1h comenzaría en abril de 2023 y dejaría los ZIP 1h de enero–marzo fuera del dataset de campaña. No cambia los dos desarrollos 4h ni las cuatro validaciones; el OOS enero de 2025–mayo de 2026 y el holdout permanecen iguales.

| Efecto calculado sin precios ni señales | Actual | Si se aprobara |
|---|---:|---:|
| Velas de cada desarrollo 1h | 17.544 | 15.384 |
| Ventanas OOS de cada desarrollo 1h | 30 | 25 |
| Velas 1h finales sin probar | 64 | 484 |
| Unidades de trabajo, desarrollo 1h medias | 497.400 | 414.500 |
| Unidades de trabajo, desarrollo 1h Donchian | 10.702.800 | 8.919.000 |
| Ventanas OOS de cada validación 1h/4h | 24 | 24 |
| Ventanas de los ocho perfiles, total | 216 | 206 |

El primer test 1h de desarrollo pasa de `2023-03-25T08:00:00Z` a `2023-06-23T08:00:00Z`; el último termina justo antes de `2024-12-11T20:00:00Z` en lugar de `2024-12-29T08:00:00Z`. Sólo cambian los dos hashes de desarrollo 1h y los identificadores futuros derivados; los otros seis hashes y presupuestos permanecen iguales. Esta autorización no permite evaluar estrategias antes de la revisión independiente del protocolo revisado.

Al escribir la evidencia original, la base de investigación estaba migrada y vacía de velas e importaciones; conservaba sólo dos filas de diagnóstico `error`, sin trabajos `running`. El [registro de preparación revisada](second_campaign_revised_preparation.md) consigna cualquier importación posterior. El worker único, el límite de 1 GiB para la aplicación y los timeouts PostgreSQL siguen siendo obligatorios. PostgreSQL permanece sin límite duro propio de memoria (`memory.max=max`); su pico previo de 529,75 MiB no garantiza el uso durante una importación real. La caracterización del OOS continúa **retrospectiva y preliminar; virginidad no verificada**.
