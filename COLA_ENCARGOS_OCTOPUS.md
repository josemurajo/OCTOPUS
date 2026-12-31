
## Encargo 9 — PENDIENTE
Prueba de ataque del 31/12 con la 3.1.10: la copia forense tardó 33 s (bien), pero «restaurar-limpio» bajaba la copia
ENTERA de C:\Users (~40 GB) a una carpeta temporal: más de una hora, y el servidor deja de esperar a los 3600 s. En el
commit 268b835 hay una restauración rápida (agentes/zerotouch_agent.py: `_restaurar_rapido`, `_desde_snapshot`, y
`restaurar_limpio(cfg, snapshot, incidente)`; lib/incidentes.py manda "incidente"). Usa la lista de la copia forense
(CAMBIADOS_RECIENTES.txt) para devolver solo lo cambiado, `restic ls` para poner lo que el virus borró, y aparta lo nuevo
a la cuarentena. Revisa (solo lectura): 1) ¿se puede escapar algo cifrado que no esté en CAMBIADOS_RECIENTES (p. ej. la
búsqueda tuvo tope de tiempo)? ¿Debería exigir algo más que busqueda_completa? 2) `--iinclude` con rutas /C/Users/...
en restic de Windows: ¿casa bien con mayúsculas/minúsculas y caracteres raros? 3) poner lo que falta en disco: ¿puede
«resucitar» miles de archivos que la persona borró a propósito después de la copia sana? (antes pasaba igual con la
completa). 4) cualquier otra cosa MAL. Respuesta en REVISION_ANTIGRAVITY_9.md: lo MAL con parche, o "TODO BIEN". Breve.
