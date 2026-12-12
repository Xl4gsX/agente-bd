# Conexión del agente con Freebuff y Ollama

El agente funciona sin LLM: usa reglas de PLN en español para detectar entidades,
atributos, relaciones y cardinalidades. El LLM es **opcional** y sirve para
enriquecer el análisis y para el modo de explicación socrática.

Este documento explica cómo conectar dos proveedores gratuitos:

- **Ollama**: modelos locales, sin enviar datos a internet.
- **Freebuff**: servicio de IA para programación con capa gratuita; el agente se
  conecta a través de un endpoint compatible con OpenAI.

> Importante: el agente solo necesita una URL compatible con OpenAI
> (`/v1/chat/completions`). No incluye claves ni tokens de terceros. Usa Freebuff
> únicamente mediante acceso autorizado y respetando sus términos de servicio.
> No se documentan ni se implementan mecanismos para evadir controles del
> proveedor.

---

## 1. Cómo decide el agente entre reglas y LLM

| Situación | Comportamiento |
| --- | --- |
| No hay variables `LLM_*` | Modo local basado en reglas. El requerimiento no sale del equipo. |
| `LLM_PROVIDER=ollama` | Envía el requerimiento a Ollama en `localhost`. |
| `LLM_PROVIDER=freebuff` y clave configurada | Envía el requerimiento al endpoint de Freebuff. |
| El LLM falla o tarda demasiado | Se conserva el análisis por reglas y se registra el error. |

Todo lo que propone el LLM se marca como **inferido** y aparece en la sección de
supuestos. El estudiante debe confirmarlo.

---

## 2. Ollama (recomendado para privacidad)

### 2.1 Instalación

1. Descarga Ollama desde <https://ollama.com/download>.
2. Instala y verifica que el servicio esté activo:

```powershell
ollama --version
ollama list
```

3. Descarga un modelo. Para equipos modestos se recomienda un modelo pequeño:

```powershell
ollama pull llama3.2:3b
```

Opciones habituales:

| Modelo | Tamaño aproximado | Uso sugerido |
| --- | --- | --- |
| `llama3.2:3b` | ~2 GB | Equipos con 8 GB de RAM |
| `llama3.2` | ~4.7 GB | Equipos con 16 GB de RAM |
| `qwen2.5:7b` | ~4.7 GB | Buen equilibrio en español |
| `mistral` | ~4.1 GB | Alternativa general |

### 2.2 Verificar el endpoint compatible con OpenAI

Ollama expone `http://localhost:11434/v1`.

```powershell
Invoke-RestMethod `
  -Uri "http://localhost:11434/v1/chat/completions" `
  -Method Post `
  -ContentType "application/json" `
  -Body '{"model":"llama3.2:3b","messages":[{"role":"user","content":"Hola"}]}'
```

Si responde con un JSON que contiene `choices`, el endpoint está listo.

### 2.3 Configurar el agente en PowerShell

```powershell
$env:LLM_PROVIDER = "ollama"
$env:LLM_MODEL    = "llama3.2:3b"
$env:LLM_BASE_URL = "http://localhost:11434/v1"
$env:LLM_TIMEOUT  = "60"

python run.py --web
```

No se necesita `LLM_API_KEY`. Si el puerto cambió, ajusta `LLM_BASE_URL`.

### 2.4 Configurar el agente en bash

```bash
export LLM_PROVIDER=ollama
export LLM_MODEL=llama3.2:3b
export LLM_BASE_URL=http://localhost:11434/v1
export LLM_TIMEOUT=60

python run.py --web
```

### 2.5 Verificar desde el agente

Abre `http://localhost:8000` y revisa el indicador de estado, o consulta:

```powershell
Invoke-RestMethod http://localhost:8000/api/health
```

Debe aparecer `"llm": {"enabled": true, "provider": "ollama", ...}`.

### 2.6 Notas de rendimiento

- El primer token puede tardar varios segundos mientras el modelo se carga.
- Si el equipo tiene poca RAM, usa `llama3.2:3b` o `qwen2.5:3b`.
- Si el agente devuelve error de tiempo de espera, aumenta `LLM_TIMEOUT`.
- Ollama no envía el requerimiento a internet: es la opción más adecuada si el
  texto contiene nombres, matrículas o datos de estudiantes.

---

## 3. Freebuff

Freebuff es un servicio de IA para programación con capa gratuita. El agente no
depende de su SDK: se conecta a un endpoint **compatible con OpenAI**.

### 3.1 Requisitos y advertencia de uso

- Necesitas una cuenta y acceso autorizado a Freebuff.
- La disponibilidad, los modelos y los límites de la capa gratuita pueden
  cambiar sin aviso.
- No uses tokens de terceros ni automatices la creación de cuentas.
- Revisa los términos de Freebuff antes de enviar requerimientos.
- Si el acceso directo a la API no está permitido para tu cuenta, usa la vía
  oficial que Freebuff indique (por ejemplo, su cliente o un gateway
  compatible autorizado).

### 3.2 Opción A: endpoint compatible alojado

Si dispones de una clave emitida por un servicio compatible con Freebuff,
configura:

```powershell
$env:LLM_PROVIDER = "freebuff"
$env:LLM_API_KEY  = "<TU_CLAVE_FREEBUFF>"
$env:LLM_MODEL    = "freebuff/deepseek/deepseek-v4-flash"
$env:LLM_BASE_URL = "https://open.freebuff.app/v1"
$env:LLM_TIMEOUT  = "60"

python run.py --web
```

`LLM_BASE_URL` y `LLM_MODEL` son configurables porque los nombres de modelo
pueden variar. Consulta la lista de modelos disponibles en tu proveedor:

```powershell
Invoke-RestMethod `
  -Uri "https://open.freebuff.app/v1/models" `
  -Headers @{ Authorization = "Bearer <TU_CLAVE_FREEBUFF>" }
```

### 3.3 Opción B: gateway local compatible con OpenAI

Si ya tienes un gateway local autorizado que expone Freebuff como API compatible
con OpenAI (por ejemplo, en `http://localhost:23333/v1`), apunta el agente a esa
URL:

```powershell
$env:LLM_PROVIDER = "freebuff"
$env:LLM_BASE_URL = "http://localhost:23333/v1"
$env:LLM_MODEL    = "freebuff/deepseek/deepseek-v4-flash"
$env:LLM_API_KEY  = "no-necesaria"
$env:LLM_TIMEOUT  = "60"

python run.py --web
```

El agente acepta cualquier URL local (`localhost` o `127.0.0.1`) sin exigir
clave. Si tu gateway exige una, colócala en `LLM_API_KEY`.

> El repositorio no incluye ni configura gateways de terceros. La instalación,
> el inicio de sesión y el cumplimiento de los términos del proveedor son
> responsabilidad de quien despliega el sistema.

### 3.4 Verificar el endpoint

```powershell
$body = @{
  model = "freebuff/deepseek/deepseek-v4-flash"
  messages = @(@{ role = "user"; content = "Responde solo: ok" })
} | ConvertTo-Json -Depth 5

Invoke-RestMethod `
  -Uri "http://localhost:23333/v1/chat/completions" `
  -Method Post `
  -ContentType "application/json" `
  -Body $body
```

Si recibes `choices[0].message.content`, el agente podrá usarlo.

### 3.5 Qué hace el agente con Freebuff

1. Envía el requerimiento con un prompt que exige JSON estricto.
2. Espera entidades, atributos, relaciones, cardinalidades y reglas.
3. Fusiona solo la información nueva; no sobrescribe lo que el estudiante ya
   confirmó.
4. Marca todo lo aportado por el LLM como **inferido**.
5. Si el proveedor falla, continúa con el análisis por reglas.

---

## 4. Variables de entorno

| Variable | Obligatoria | Descripción |
| --- | --- | --- |
| `LLM_PROVIDER` | Sí, para activar el LLM | `ollama`, `freebuff`, `groq`, `openrouter`, `openai` o `gemini`. |
| `LLM_MODEL` | No | Nombre del modelo. Tiene un valor por defecto por proveedor. |
| `LLM_BASE_URL` | No | URL base compatible con OpenAI. Útil para gateways locales. |
| `LLM_API_KEY` | Según el proveedor | Clave del proveedor. No se necesita para Ollama ni para URLs locales. |
| `LLM_TIMEOUT` | No | Segundos de espera. Valor por defecto: 45. |

Ejemplo de configuración temporal en PowerShell (solo para la sesión actual):

```powershell
$env:LLM_PROVIDER = "ollama"
$env:LLM_MODEL = "llama3.2:3b"
python run.py --web
```

Para que la configuración persista, defínela en el perfil de PowerShell o en el
script de arranque del servidor. **Nunca** escribas claves reales en el
repositorio ni en capturas de pantalla.

---

## 5. Solución de problemas

| Síntoma | Causa probable | Solución |
| --- | --- | --- |
| `enabled: false` | Faltan variables o la clave | Revisa `LLM_PROVIDER`, `LLM_BASE_URL` y `LLM_API_KEY`. |
| `Connection refused` con Ollama | El servicio no está activo | Ejecuta `ollama serve` o abre la aplicación. |
| `model not found` | El modelo no está descargado | Ejecuta `ollama pull <modelo>` y usa el mismo nombre. |
| `HTTP 401` con Freebuff | Clave inválida o vencida | Genera una clave autorizada nueva. |
| `HTTP 429` | Límite de la capa gratuita | Espera o cambia a Ollama. |
| `HTTP 403` | Acceso no autorizado para tu cuenta | Usa la vía oficial que indique el proveedor. |
| Tiempo de espera agotado | Modelo grande o equipo lento | Aumenta `LLM_TIMEOUT` o usa un modelo más pequeño. |
| El agente ignora al LLM | El LLM devolvió JSON inválido | Revisa `/api/health` y el campo `error`; el modo por reglas sigue funcionando. |

---

## 6. Privacidad y ética

- Con **Ollama**, el requerimiento no sale del equipo. Es la opción recomendada
  para datos de estudiantes.
- Con **Freebuff** u otro proveedor en la nube, el texto del requerimiento se
  envía al proveedor. No incluyas nombres, matrículas, correos ni datos
  personales innecesarios.
- El agente muestra los supuestos y las decisiones para que el estudiante pueda
  auditarlos; no entrega una solución “para copiar” sin justificación.
- La validación automática no sustituye la revisión del docente ni la ejecución
  del script en MySQL o PostgreSQL.

---

## 7. Referencias rápidas

- Ollama: <https://ollama.com>
- Documentación de la API compatible con OpenAI de Ollama:
  <https://github.com/ollama/ollama/blob/main/docs/openai.md>
- Freebuff: <https://freebuff.com>
- Endpoint compatible de referencia: `https://open.freebuff.app/v1`
