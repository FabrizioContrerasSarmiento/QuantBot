# Segunda campaña: investigación cerrada

**CERRADA.** Se conservan los ocho experimentos ejecutados exactamente una vez y la clasificación definitiva del protocolo: **DESCARTAR** para medias 1h, Donchian 1h, medias 4h y Donchian 4h. Ninguna hipótesis es candidata. No se modificarán ni optimizarán estas estrategias para rescatar la campaña.

Las conclusiones son **retrospectivas y preliminares, con virginidad del OOS no verificada**. La clasificación cierra estos experimentos bajo sus períodos, costos y variantes; no prueba que toda estrategia de tendencia falle en cualquier mercado. El holdout reservado desde `2026-07-01T00:00:00Z` permanece reservado y no se consultó durante el cierre.

El commit de resultados es `2c5fa5aff84160b22b22ec6cc4f781c897af74d3`. Se volvieron a verificar los hashes de los 34 miembros del [paquete de artefactos](second_campaign_artifacts.tar.gz), sus ocho respuestas y snapshots, las tablas y el respaldo PostgreSQL. Se preservan 75.500 barras al sumar los snapshots de experimentos que comparten fuentes, 206 ventanas OOS, métricas exactas, parámetros, costos, logs, identificación de código e imagen y manifiestos. Las 35.250 velas fuente y 79 manifiestos de importación siguen conservados.

- Configuraciones SHA-256: `23a46846da3321cce63f843ebf9296a5c7023093fbde501be4b313b8b20457d3`.
- Protocolo SHA-256: `c38eff1b33029f948739e9fc4ab0231c79cc41ba443e96735856d488e44679c3`.
- Paquete de resultados SHA-256: `de4297724836a4abe115d01f58757fb1e476d9edcbfe3ec67643103614e8c470`.
- Respaldo PostgreSQL SHA-256: `0cee9a87e27ff2c6051880b616bb198260af68b5f95d9a19c84d99829051ae71`; se verificaron tanto sus bytes como su catálogo mediante `pg_restore --list`, sin restaurarlo.

El [informe completo](second_campaign.md), [resultados](second_campaign_results.csv), [ventanas](second_campaign_windows.csv), [manifiesto de ejecución](second_campaign_manifest.json) y [registro de cierre](second_campaign_closure.json) permiten revisar la evidencia sin repetir experimentos. El respaldo completo y los ZIP originales permanecen en los directorios locales consignados en los manifiestos; Git conserva además todos los snapshots de evaluación. El cierre no sustituye esos artefactos ni borra resultados negativos.

Antes de apagar servicios, PostgreSQL tenía ocho resultados `completed`, dos errores históricos de diagnóstico y cero `running`; no había otros clientes activos. Backend y PostgreSQL se detuvieron normalmente con código 0. El volumen `infra_quantbot-postgres` y el respaldo se conservaron; no se borraron contenedores ni volúmenes. Trading real sigue configurado como deshabilitado. No se fusionó `main`.

La [comparación de posibles mercados](next_market_feasibility.md) es únicamente documental. No se descargaron series nuevas de precios, no se ejecutaron backtests ni se inició integración, paper trading u operación real. Cualquier investigación posterior requiere una decisión nueva del usuario.
