"""AgenteBD: agente basico para analisis de requerimientos y modelado de datos.

El paquete implementa tres roles cooperativos:
- entrevistador: detecta ambiguedades y formula preguntas socraticas;
- modelador: propone el modelo E-R y el modelo relacional;
- validador: revisa normalizacion, claves e integridad antes de generar SQL.
"""

__version__ = "1.0.0"
__all__ = ["__version__"]
