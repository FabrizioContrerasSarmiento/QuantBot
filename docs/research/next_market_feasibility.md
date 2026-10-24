# Evaluación acotada de MES, MNQ, MGC y ETHUSDT

**Recomendación: GO acotado para considerar una única prueba exploratoria futura de ETHUSDT Spot 4h; NO-GO para ampliar QuantBot a futuros ahora.** La ventaja de ETH es el costo de datos y compatibilidad contable, no evidencia de rentabilidad. Esta comparación no autoriza ejecutar la prueba ni iniciar desarrollo. La segunda campaña BTC queda cerrada con sus cuatro hipótesis descartadas.

## Comparación

Las hipótesis siguientes son preguntas para un eventual protocolo, no estrategias implementadas ni resultados. Se mantiene la regla Donchian ya existente (18/22, selección exclusivamente en entrenamiento), sin ajustarla a los resultados BTC. Una prueba debería exigir retorno neto positivo a costos base y adversos y comparación explícita con efectivo y buy-and-hold; nada de esto se ha medido en los mercados nuevos.

| Mercado | Hipótesis concreta que podría investigarse | Datos: disponibilidad y calidad | Diferencia con QuantBot y trabajo estimado | Riesgo principal |
|---|---|---|---|---|
| MES, Micro E-mini S&P 500 | La ruptura 4h long/flat captura tendencias bursátiles suficientemente persistentes para superar costos y efectivo, sin confundir beta del índice con ventaja activa frente a buy-and-hold. | Histórico por vencimiento disponible mediante CME DataMine/proveedores. Hace falta confirmar cobertura, licencia, volumen y roll; no se dispone aquí de un dataset inventariado ni de cotización. ES continuo no demuestra fills de MES. | Contrato de USD 5/punto, tick USD 1,25, contratos enteros, sesiones/feriados, liquidación diaria, margen y roll trimestral con liquidación financiera. **15–30 jornadas-persona**, más revisión independiente. | Elegir horarios/roll/ventanas después de observar crisis y mercados alcistas; confundir carry o ajustes de serie con PnL. |
| MNQ, Micro E-mini Nasdaq-100 | La misma regla captura persistencia del Nasdaq después de fricción, sin que el resultado dependa de un único ciclo tecnológico. | Mismas necesidades de datos por vencimiento; cotización histórica pendiente. Los datos NQ no sustituyen la liquidez de MNQ. | USD 2/punto, tick USD 0,50; mismo cambio contable/calendario que MES. **15–30 jornadas-persona**, más revisión. | Concentración tecnológica y cambios de volatilidad; MES y MNQ tampoco serían réplicas independientes. |
| MGC, Micro Gold | Las rupturas de oro sobreviven comisiones, liquidez y roll y producen ventaja neta frente a efectivo y una posición pasiva comparable. | CME/proveedor por contrato; imprescindible revisar meses negociados y liquidez. Precio histórico/licencia sin cotizar. | 10 onzas troy, tick USD 1; entrega física mediante ACE, aviso/vencimiento, roll y margen. **20–35 jornadas-persona**, más revisión. | Serie continua ajustada que inventa retornos, selección retrospectiva de episodios macro y retener un contrato entregable. |
| ETHUSDT Spot | La regla Donchian 4h sin modificar conserva retorno OOS neto positivo bajo costos base/adversos y supera efectivo y buy-and-hold sin depender de una ventana. | ZIP públicos Binance sin costo, con checksums. Sólo se comprobaron existencia y checksum publicado de dos archivos 4h anteriores a junio de 2026; **no** la continuidad de todos los meses. Cero velas ETH importadas. | Se conserva cartera spot, T+1 y ledger OOS. El importador actual fija BTCUSDT: habría que permitir ETH con procedencia y pruebas de compatibilidad, y comprobar filtros del par. **3–5 jornadas-persona**, más revisión acotada; sin cambiar reglas financieras. | Compartir shocks cripto con BTC, cambios del protocolo Ethereum, sesgo de elegir otro mercado tras un fracaso. Correlación no cuantificada aquí. |

Los esfuerzos son órdenes de magnitud de ingeniería, no presupuestos contratados: incluyen preparación de datos y verificación de una primera prueba, sin UI, broker ni automatización. No conocemos tarifa de trabajo, presupuesto, proveedor contratado, residencia/eligibilidad de broker ni capital disponible: no se puede estimar honestamente un costo total en USD. No se compraron ni descargaron históricos de futuros ni de ETH.

## Costos aproximados y capital

Referencia de broker: plan gratuito de NinjaTrader, tabla de comisiones publicada **al 14/08/2026**; márgenes de otra tabla **al 31/08/2026**. No son cotizaciones actuales garantizadas para el usuario. La comisión indicada incluye broker, exchange/NFA y clearing. No se aplicaron planes pagos o descuentos. Deben actualizarse antes de cualquier estudio que pretenda reproducir condiciones de una cuenta específica.

| Mercado | Comisión total ida/vuelta, 1 contrato | Fricción ilustrativa ida/vuelta, comisión incluida | Margen inicial / mantenimiento publicado | Costo de datos históricos |
|---|---:|---:|---:|---|
| MES | USD 1,88 | USD 5,63–9,38 | USD 2.863,17 / 2.602,88 | **N/D:** falta cotización por período, granularidad y licencia. |
| MNQ | USD 1,88 | USD 3,38–4,88 | USD 4.647,32 / 4.224,83 | **N/D:** misma limitación. |
| MGC | USD 2,58 | USD 5,58–8,58 | USD 2.472,80 / 2.248,00 | **N/D:** misma limitación. |
| ETHUSDT Spot | Referencia regular: 0,10 % por lado, aproximadamente 0,20 % ida/vuelta | Aproximadamente **0,32–0,65 %** del nominal estable | Compra completamente financiada; sin margen ni liquidación por apalancamiento | **USD 0** por archivos públicos; trabajo, almacenamiento y cómputo no cotizados. |

Las bandas de futuros **no son spreads observados**: representan un spread completo de 1 tick más 1 tick de slippage por lado (3 ticks totales), o 2 ticks de spread más 2 por lado (6 ticks). No incluyen carry ni roll. En ETH se ilustra comisión base/adversa de 0,10/0,20 % por lado, spread completo de 2/5 bps y slippage de 5/10 bps por lado, igual que los escenarios existentes; no se midieron spreads ETH. El impacto real de tamaño, noticias, horario y liquidez permanece sin estimar. Un tick más barato no implica menor riesgo.

Los márgenes intradía anunciados (MES USD 50, MNQ USD 100, MGC USD 200) **no son capital suficiente** para una estrategia 4h con posiciones entre sesiones. El capital simulado debe cubrir margen inicial, pérdida adversa, costos y colchón para cambios de margen. No se puede fijar ese colchón sin horizonte de riesgo y tamaño de posición. Los USD 1.000 usados en la campaña BTC ni siquiera cubren los márgenes iniciales publicados de estos futuros. No hace falta depositar capital real para una prueba histórica.

En futuros hay liquidación diaria de ganancias/pérdidas, posibles subidas de margen y liquidación forzada; un gap puede producir pérdidas superiores al depósito. El carry de índices incorpora financiación y dividendos; en oro intervienen financiación, almacenamiento y base. Cada roll exige fills/costos verificables; mantener MGC hasta entrega añade obligaciones y cargos de almacenamiento de ACE. No existe un funding periódico de perpetuos que se pueda copiar como sustituto de estos conceptos.

En ETH Spot completamente financiado no se asume préstamo, funding ni staking; permanecen costo de oportunidad, riesgo de custodia, USDT y caída del activo. Los fees de retiro/red no forman parte de una compraventa interna si no se retiran fondos.

## Decisión acotada

La única alternativa recomendada para una **decisión posterior** es **ETHUSDT Spot 4h con Donchian 18/22 intacto y el selector actual**. La pregunta es transferencia entre activos, no rescatar BTC cambiando parámetros. Los datos gratuitos y el posible uso del mismo ledger permiten limitar el costo técnico; no hay que construir ahora contabilidad de derivados. La elección es retrospectiva, hecha con conocimiento del fracaso BTC, y no convierte ningún período ETH correlacionado en confirmación independiente.

El GO queda limitado a estudiar un solo protocolo, con techo propuesto de cinco jornadas de ingeniería antes de cualquier evaluación y sin tocar reglas financieras auditadas. Si exige rehacer contabilidad o no hay serie íntegra, sería NO-GO. Períodos y criterios deberán congelarse y revisarse antes de cualquier prueba; el holdout reservado desde julio de 2026 no se abre ni se reasigna. No se propone barrer pares, horarios o parámetros ni pasar sucesivamente por otros activos hasta obtener un positivo.

**MES, MNQ y MGC: NO-GO en el alcance actual.** El salto a contratos enteros, calendarios, margen y vencimientos requiere otra inversión y validación contable. Reutilizar el portafolio spot cambiando el símbolo generaría resultados no confiables. ETH es una propuesta de investigación de menor costo, no una candidata de trading ni una autorización para operar. Hoy no se implementó ni ejecutó ninguna de estas alternativas.

## Fuentes y límites comprobados

- [CME: ficha de Micro E-mini](https://www.cmegroup.com/trading/equity-index/files/cme-micro-e-mini-futures-fact-card.pdf): multiplicadores, ticks, horarios, contratos y liquidación.
- [COMEX, capítulo 120: Micro Gold](https://www.cmegroup.com/rulebook/COMEX/1a/120.pdf): 10 onzas, incremento de USD 0,10/onza y entrega mediante ACE.
- [NinjaTrader: comisiones](https://ninjatrader.com/pricing/commissions/) y [márgenes](https://ninjatrader.com/pricing/margins/): referencias con las fechas anteriores, no compromisos de cuenta.
- [CME DataMine](https://www.cmegroup.com/market-data/datamine-historical-data.html) y [método de cotización histórica Databento](https://databento.com/docs/api-reference-historical/metadata/metadata-get-cost): disponibilidad comercial y costo dependiente de la solicitud; no se obtuvo precio final ni se usó una cuenta de datos.
- [Binance: archivos públicos y checksums](https://github.com/binance/binance-public-data), [fees spot](https://www.binance.com/en/fee/trading) y [archivo ETH 4h de ejemplo](https://data.binance.vision/data/spot/monthly/klines/ETHUSDT/4h/ETHUSDT-4h-2023-04.zip): se consultaron documentación, HEAD y checksums, sin descargar OHLCV. La calidad y continuidad de todo un período ETH siguen pendientes.

Los [hechos extraídos y hashes de fuentes](next_market_sources.json) separan tarifas publicadas, márgenes, hipótesis de fricción y estimaciones de esfuerzo. La compatibilidad se comprobó leyendo `Portfolio` (spot sin deuda, apalancamiento o cortos), el importador BTCUSDT y los contratos de configuración; no se modificó código ni se ejecutó un backtest. Ambos servicios locales quedaron apagados conservando volumen y respaldo.
