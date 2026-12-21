# Norte Bursátil

Aplicación web local que analiza acciones cotizadas en EE. UU. —con foco en tecnología—, mide su progreso, altas y bajas desde la salida a bolsa y emite un veredicto cuantitativo explicado en español sobre qué acción es la más idónea para invertir a largo plazo (3–5 años) y a mediano plazo (6–18 meses), y por qué.

El backend es FastAPI (Python) y el frontend es HTML/CSS/JavaScript vanilla con SVG propio: sin CDN, sin frameworks y sin modelos de lenguaje. La narrativa del veredicto se redacta con reglas a partir de los propios datos.

## Arranque rápido

Requisitos: Python 3.11+ (probado con 3.14) y conexión a internet para la primera descarga de datos.

```bash
cd /home/calarcon/projects/brujula-bursatil
python3 -m pip install -r requirements.txt
./run.sh                 # sirve en http://127.0.0.1:8095/
```

- `PORT=8080 HOST=127.0.0.1 ./run.sh` cambia la dirección de escucha.
- `./run.sh ingest` descarga el universo base; `./run.sh ingest --force` ignora la caché y vuelve a bajar todo.
- `./run.sh test` ejecuta la suite de pruebas.
- Si `data/cache/` tiene menos de 50 archivos, `run.sh` lanza la ingesta inicial (~90 s con 6 hilos).

En este entorno la caché ya está poblada: 546 valores analizados (545 del universo base más CRWV, añadido bajo demanda) con datos al **18 de diciembre de 2026**.

## Qué ofrece la interfaz

- **Veredicto del inversionista**: para el horizonte elegido destaca la acción nº 1, su puntuación 0–100, la tesis en tres pilares, por qué gana, riesgos, cómo entrar y gestionar la posición, y contexto frente al S&P 500.
- **Podio, líderes por factor y zona de riesgo**: top 5 del ranking, mejores acciones de cada bloque del modelo y las más débiles.
- **Ranking completo**: tabla ordenable por horizonte con filtros por sector (incluido «Solo tecnología»), búsqueda por ticker o nombre, paginación y columna del otro horizonte.
- **Ficha de cualquier acción**: precio y estado de mercado, descripción, gráfico interactivo desde la IPO (escala logarítmica/lineal, rangos IPO/5 años/1 año, marcadores de máximo y mínimo históricos; al pasar el cursor por el gráfico se ve la fecha y los valores de ese día: apertura, máximo, mínimo, cierre y volumen), métricas clave (valoración, crecimiento, solidez, bolsa y riesgo, analistas), narrativa propia (a favor / en contra / riesgos / gestión), desglose auditable de la puntuación por categoría y factor y, al final, un resumen en lenguaje sencillo para quien no es experto en finanzas.
- **Buscador con análisis bajo demanda**: cualquier ticker cotizado en EE. UU. que no esté en el universo base se descarga, puntúa y añade al ranking.
- **Actualización**: botón «Actualizar» con barra de progreso que refresca cotizaciones, fundamentales e historiales de todo el universo.
- **Metodología abierta**: modal y `#metodo` con pesos, factores, reglas, fuentes y limitaciones.

## Fuentes de datos

| Fuente | Uso |
| --- | --- |
| [StockAnalysis.com](https://stockanalysis.com) (`__data.json`, `statistics`, `api/symbol/s/{sym}/history?range=5Y`, `api/search`) | Perfil, sector, industria, fecha de IPO, cotización, fundamentales, ratios, consenso de analistas y precios diarios ajustados de 5 años. |
| [CNBC](https://ts-api.cnbc.com/harmony/app/charts/ALL.json) | Barras trimestrales ajustadas por splits desde el primer trimestre cotizado (máximos/mínimos históricos, CAGR y drawdown desde IPO) y benchmark SPY (1 año diario / 5 años semanales). |

Yahoo Finance se descartó por bloqueos HTTP 429 persistentes desde esta IP; Stooq, Nasdaq API, WSJ y MarketWatch también resultaron inaccesibles en la fase de descubrimiento.

## Universo

- **Base (545)**: constituyentes del S&P 500 (Wikipedia) más 42 tecnológicas de crecimiento y ADR relevantes definidas en `app/universe.py` y guardadas en `data/universe.json`.
- **Tecnológicas**: 140 valores (sectores Technology y Communication Services), tratados como foco tecnológico en el filtro «Solo tecnología».
- **Bajo demanda**: `POST /api/analyze` valida el ticker, descarga sus datos, recalcula el ranking y lo incorpora a la caché. Ejemplo verificado: `CRWV` (CoreWeave) pasó a ocupar el puesto 339 de 546 en largo plazo.

## Modelo de puntuación

Cada factor bruto se convierte en un percentil 0–100 dentro del universo (mejor valor = 100; los factores de cola larga se rankean en logaritmo). Los factores booleanos o de zona óptima (medias móviles, cruce dorado, RSI, beta, consenso) se puntúan de forma absoluta. Un dato ausente recibe 50 neutro, salvo en valoración: una empresa sin beneficios o con flujo de caja negativo recibe 12 puntos en P/E proyectado, PEG, EV/EBITDA y precio/FCF. La nota de cada bloque es la media ponderada de sus factores y la nota final, la media ponderada de los bloques.

**Largo plazo · 3–5 años (modelo GARP)**

| Bloque | Peso | Factores (peso dentro del bloque) |
| --- | --- | --- |
| Crecimiento | 25 % | Ingresos TTM 20 %, BPA TTM 15 %, CAGR ingresos 3a 20 %, CAGR BPA 3a 15 %, crecimiento esperado BPA 3a 30 % |
| Calidad y rentabilidad | 20 % | Margen bruto, margen operativo, margen de FCF y ROIC (25 % cada uno) |
| Solidez financiera | 10 % | Deuda/Patrimonio 30 %, caja neta/capitalización 25 %, razón corriente 15 %, años con beneficio positivo 30 % |
| Valoración | 15 % | PEG 25 %, P/E proyectado 25 %, EV/EBITDA 15 %, precio/FCF 20 %, precio/ventas 15 % |
| Retorno y consistencia desde IPO | 15 % | CAGR desde IPO 35 %, máxima caída desde IPO 25 %, años con retorno positivo 20 %, caída desde máximo 20 % |
| Tendencia y fuerza relativa | 10 % | Retorno 5a 25 %, retorno 3a 20 %, alpha 1a 25 %, sobre media de 200 sesiones 15 %, distancia al máximo 52s 15 % |
| Sentimiento de analistas | 5 % | Consenso 55 %, potencial al precio objetivo 45 % |

**Mediano plazo · 6–18 meses (modelo táctico)**

| Bloque | Peso | Factores (peso dentro del bloque) |
| --- | --- | --- |
| Momentum | 30 % | Retorno 6m 30 %, 3m 25 %, 12m 20 %, momentum 12-1 15 %, zona de RSI 10 % |
| Tendencia y fuerza relativa | 20 % | Sobre media 50 20 %, cruce dorado 20 %, sobre media 200 15 %, alpha 1a 25 %, distancia al máximo 52s 20 % |
| Catalizadores y crecimiento | 20 % | Ingresos TTM 30 %, BPA TTM 25 %, crecimiento esperado BPA 3a 25 %, potencial al objetivo 20 % |
| Valoración relativa | 10 % | P/E proyectado 30 %, PEG 30 %, EV/EBITDA 20 %, precio/FCF 20 % |
| Riesgo | 10 % | Volatilidad 1a 35 %, máxima caída 5a 25 %, beta 20 %, % de cortos 20 % |
| Calidad | 10 % | Margen operativo 35 %, margen de FCF 35 %, ROIC 30 % |

La pestaña «Metodología» de la aplicación y `GET /api/methodology` exponen estos pesos, la descripción de cada factor, las reglas y las limitaciones. La ficha de cada acción permite desplegar cada bloque y auditar valor bruto, puntuación, peso y aporte de cada factor.

### Historial desde la salida a bolsa

Se usan barras trimestrales ajustadas por splits (CNBC) desde el primer trimestre cotizado: máximo y mínimo históricos intra-trimestre, CAGR desde el primer cierre, retorno total y múltiplo desde IPO, máxima caída pico-valle y reparto de años positivos. Los retornos a 1, 3 y 5 años, la volatilidad, el RSI, las medias móviles y los drawdowns recientes usan cierres diarios ajustados por dividendos y splits (últimos 5 años). El retorno desde IPO es de precio (sin dividendos).

## Veredicto y narrativa

`app/narrative.py` construye el veredicto sin LLM: titular, entradilla, tres pilares ordenados por contribución (peso × puntuación), por qué gana frente al segundo, comparaciones con el S&P 500, riesgos priorizados por reglas (valoración, concentración, volatilidad, caída desde máximos, cortos, etc.), pasos de entrada y gestión según el perfil de la acción, contexto de mercado, podio, líderes por bloque, zona de riesgo, pesos y aviso legal. La ficha reutiliza el mismo motor para generar fortalezas, debilidades y riesgos propios, y añade al final un resumen en lenguaje sencillo: qué dicen las métricas clave, cómo se equilibran los comentarios a favor y en contra, qué significa para el inversor y qué vigilar.

## API HTTP

| Método y ruta | Uso |
| --- | --- |
| `GET /` | Aplicación web. |
| `GET /api/status` | Cobertura, fecha de datos, benchmark, progreso de actualización. |
| `GET /api/rankings?horizon=long|medium&sector=&tech_only=&q=&limit=&offset=` | Ranking filtrado y paginado. |
| `GET /api/verdict?horizon=long|medium` | Veredicto completo del horizonte. |
| `GET /api/stock/{symbol}` | Ficha con métricas, puntuaciones, narrativas, gráfico y calidad del dato. |
| `GET /api/search?q=` | Búsqueda local y remota de tickers. |
| `POST /api/analyze` `{"ticker": "CRWV"}` | Análisis bajo demanda de un ticker nuevo. |
| `POST /api/refresh` `{"force": true}` (o `{"ticker":"MU"}`) | Actualización total en segundo plano o de un solo valor. |
| `GET /api/methodology` | Metodología completa en JSON. |
| `GET /api/docs` | Documentación OpenAPI interactiva. |

## Estructura del proyecto

```text
brujula-bursatil/
├── app/
│   ├── config.py         # rutas, TTL, sectores en español, pesos y etiquetas de factores
│   ├── dataprovider.py   # cliente HTTP con reintentos y parsers de StockAnalysis / CNBC
│   ├── universe.py       # S&P 500 (Wikipedia) + extras tecnológicos -> data/universe.json
│   ├── ingest.py         # caché atómica por símbolo y CLI de ingesta paralela
│   ├── metrics.py        # retornos, riesgo, técnicos, IPO, fundamentales y factores
│   ├── scoring.py        # percentiles, categorías y ranking por horizonte
│   ├── narrative.py      # veredicto, ficha y texto en español
│   ├── service.py        # estado en memoria, rankings, veredicto, análisis y refresco
│   └── main.py           # API FastAPI y estáticos
├── static/               # index.html, styles.css, app.js (sin dependencias externas)
├── tests/test_core.py    # 16 pruebas unittest
├── data/                 # universe.json versionado; caché por símbolo y logs ignorados
├── requirements.txt
└── run.sh                # serve | ingest | test
```

## Caché, TTL y actualización

- Cada símbolo se guarda en `data/cache/{SYM}.json` (overview, estadísticas, historial diario, historial IPO y errores por componente); el benchmark vive en `data/cache/_benchmark.json`.
- TTL: 6 horas para perfil, estadísticas e historial diario; 24 horas para el historial IPO; 6 horas para el benchmark.
- Al arrancar, el servicio carga la caché y recalcula todo el modelo en torno a 1–2 segundos.
- El botón «Actualizar» lanza `POST /api/refresh`: refresca los 546 valores en paralelo (unos 100 s), informa del progreso en la cabecera y recarga el modelo al terminar.

## Pruebas

```bash
./run.sh test
# o: python3 -m unittest discover -s tests -v
```

Las 16 pruebas usan la caché local (sin descargas; la búsqueda remota se simula con un mock) y cubren universo, métricas, traducción del consenso de analistas, pesos del modelo, orden y paginación del ranking, filtros, narrativa del veredicto y de la ficha, el resumen en lenguaje sencillo de todas las acciones y los endpoints principales, incluidos los errores 400/404/422.

## Límites y aviso

- **No es asesoría financiera**: el contenido es educativo y cuantitativo; rentabilidades pasadas no garantizan resultados futuros.
- El modelo es cuantitativo: no lee noticias, no interpreta llamadas de resultados ni conoce cambios regulatorios o competitivos recientes.
- Los datos provienen de fuentes públicas gratuitas (StockAnalysis/S&P Global y CNBC) y pueden llegar con retraso; las cotizaciones pueden tener 15 minutos de demora.
- El universo base son 545 valores (S&P 500 + extras); no cubre miles de microempresas ni el mercado OTC. El análisis desde IPO de empresas anteriores a 1980 usa la serie disponible desde ese año.
- La puntuación mide calidad relativa dentro del universo con los datos disponibles hoy; un score alto no garantiza ganancias.
- El proveedor puede limitar o cambiar sus endpoints; la caché permite seguir operando con los últimos datos válidos.
