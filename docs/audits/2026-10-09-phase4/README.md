# Auditoría independiente de Fase 4

Auditoría del commit `8fde8b4e8ff1c7c197b6f420ce240af26f5895d1`, realizada el 9 de octubre de 2026. Estos archivos documentan hallazgos; no corrigen ni modifican el motor.

- [Informe completo](INFORME.md): veredicto, hallazgos con referencias al código, cálculos y limitaciones.
- [Pruebas independientes](test_independent_audit.py): reproducciones y comprobaciones contables.
- [Resultados archivados](test-results.txt): salida de la ejecución publicada.
- [Evidencia numérica](evidence.json): valores observados en los contraejemplos.

## Reproducir

Requiere las dependencias de `backend/requirements.txt`, Node.js para comprobar la función del gráfico y PostgreSQL para tres casos de persistencia. Ejecutar desde la raíz del repositorio.

Definir `QUANTBOT_AUDIT_DATABASE_URL` con una URL SQLAlchemy `postgresql+psycopg` de una base de desarrollo desechable. No guardar credenciales en Git. Las pruebas crean tablas de sesión en `pg_temp`; no ejecutan migraciones ni escriben en tablas persistentes. Sin esta variable se omiten explícitamente tres casos y no se considera validada la parte PostgreSQL.

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=backend \
  .venv/bin/pytest -q -p no:cacheprovider \
  docs/audits/2026-10-09-phase4/test_independent_audit.py --tb=short
```

El resultado registrado con PostgreSQL es **35 aprobados y 8 fallidos**, con código de salida **1**. Los fallos son reproducciones de los hallazgos H01–H08 y se conservan como fallos, sin desactivar aserciones ni convertirlos en aprobados. H04 y H06 expresan limitaciones del contrato auditado. Las pruebas quedan fuera de la suite predeterminada, cuyo `testpaths` apunta a `backend/tests`.

La evidencia de una nueva ejecución se escribe en un directorio temporal. Se puede fijar otro destino mediante `QUANTBOT_AUDIT_OUTPUT_DIR`; conviene usar una ruta fuera del checkout para preservar los resultados archivados. Las rutas y números de línea del log corresponden a esta copia publicable del script.

La suite existente del repositorio tenía **50 tests aprobados** en la auditoría. Los ocho fallos adicionales no deben confundirse con regresiones introducidas por este archivo documental.

La auditoría no pudo reconstruir la corrida original de 946,2455 USDT: faltan sus velas exactas, órdenes, fills, configuración completa y curva de patrimonio.
