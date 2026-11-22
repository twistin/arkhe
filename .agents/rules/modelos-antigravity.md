---
trigger: always_on
---

# Reparto de modelos en Antigravity para Arkhe

Aplica esta política al asignar modelos a subagentes (`invoke_subagent`), workers de enjambre (`swarm` / `/teamwork`) o cuando el usuario pida ajustar el modelo de la sesión:

- **Trabajo habitual (desarrollo general en Python/Starlette, JS modular y tests):**
  - `Orchestrator (Neon)` (`gemini-pro-orchestrator-neon`) o `Claude Sonnet 5.5 (Medium)` (`claude-sonnet-5-5-medium`).
  - En `invoke_subagent`: `inherit` (o el modelo habitual activo).
- **Retoques rápidos (UI, CSS, textos, documentación breve, verificaciones ligeras y ediciones mecánicas):**
  - `Gemini 3.8 Flash (Medium)` (`gemini-3.8-flash-medium`).
  - En `invoke_subagent`: `flash`.
- **Rediseños, arquitectura o bugs complejos entre capas (RAG, prompts, contratos de citas, componentes didácticos, concurrencia):**
  - `Claude Opus 5.5 (Medium)` (`claude-opus-5-5-medium`), `Claude Opus 5.5 (High)` (`claude-opus-5-5-high`) u `Orchestrator (Argon)` (`gemini-pro-orchestrator-g1-pro`).
  - En `invoke_subagent`: `pro`.
- **Criterio de esfuerzo y cuotas:**
  - Mantener `Medium` por defecto; bajar a `Low` en cambios triviales y subir a `High` solo en depuración profunda o diseño complejo.
  - Reservar `Argon` (cuota semanal) para tareas exigentes y alternar hacia la bolsa de `Claude` si baja la cuota de `Gemini`.
  - No cambiar el modelo de la conversación principal por iniciativa propia salvo que el usuario lo pida o haya falta de cuota/capacidad.
