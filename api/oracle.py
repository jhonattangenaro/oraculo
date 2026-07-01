import json
import asyncio
import aiohttp
from http.server import BaseHTTPRequestHandler

async def get_high_volume_tickers(session):
    """Escanea la API de Binance Futuros y extrae TODOS los pares en USDT con Vol > 200M"""
    url = "https://fapi.binance.com/fapi/v1/ticker/24hr"
    high_volume_tickers = []
    try:
        async with session.get(url, timeout=5) as response:
            if response.status == 200:
                data = await response.json()
                for item in data:
                    symbol = item['symbol']
                    # Filtrar solo pares que terminen en USDT
                    if symbol.endswith("USDT"):
                        # 'quoteVolume' representa el Monto Efectivo acumulado en 24h
                        volume = float(item.get('quoteVolume', 0))
                        if volume >= 200000000:  # Filtro estricto de 200 Millones de USDT
                            high_volume_tickers.append(symbol)
    except Exception as e:
        print(f"Error consultando volumen: {e}")
        
    # Respaldo mínimo de seguridad en caso de que la API de volumen falle momentáneamente
    return high_volume_tickers if high_volume_tickers else ["BTCUSDT", "ETHUSDT", "SOLUSDT"]

async def fetch_order_book(session, ticker):
    """Consulta el libro de órdenes mediante peticiones HTTP convencionales"""
    url = f"https://fapi.binance.com/fapi/v1/depth?symbol={ticker}&limit=20"
    try:
        async with session.get(url, timeout=4) as response:
            if response.status == 200:
                data = await response.json()
                return ticker, data.get("asks", []), data.get("bids", [])
    except:
        pass
    return ticker, [], []

def analyze_order_book(ticker, asks, bids):
    if not asks or not bids: 
        return None
        
    parsed_asks = [[float(p), float(q)] for p, q in asks]
    parsed_bids = [[float(p), float(q)] for p, q in bids]
    
    current_price = (parsed_asks[0][0] + parsed_bids[0][0]) / 2
    max_ask = max(parsed_asks, key=lambda x: x[1])
    max_bid = max(parsed_bids, key=lambda x: x[1])

    dist_ask = ((max_ask[0] - current_price) / current_price) * 100
    dist_bid = ((current_price - max_bid[0]) / current_price) * 100

    if dist_ask < dist_bid:
        return {
            "ticker": ticker, 
            "distance": dist_ask, 
            "shock_point": max_ask[0], 
            "type": "SHORT", 
            "stop_loss": round(max_ask[0] * 1.005, 4), 
            "target": round(max_ask[0] * 0.985, 4)
        }
    else:
        return {
            "ticker": ticker, 
            "distance": dist_bid, 
            "shock_point": max_bid[0], 
            "type": "LONG", 
            "stop_loss": round(max_bid[0] * 0.995, 4), 
            "target": round(max_bid[0] * 1.015, 4)
        }

async def process_all():
    async with aiohttp.ClientSession() as session:
        # 1. Obtener la lista viva de tickers filtrados por volumen real
        dynamic_tickers = await get_high_volume_tickers(session)
        
        # 2. Consultar los libros de órdenes en paralelo de manera asíncrona rápido
        tasks = [fetch_order_book(session, t) for t in dynamic_tickers]
        results = await asyncio.gather(*tasks)
        
        oracle_data = []
        for ticker, asks, bids in results:
            analysis = analyze_order_book(ticker, asks, bids)
            if analysis:
                oracle_data.append(analysis)
                
        # 3. Separar y ordenar
        longs = sorted([item for item in oracle_data if item["type"] == "LONG"], key=lambda x: x["distance"])
        shorts = sorted([item for item in oracle_data if item["type"] == "SHORT"], key=lambda x: x["distance"])
        return {"longs": longs, "shorts": shorts}

class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        result = loop.run_until_complete(process_all())
        loop.close()
        
        self.wfile.write(json.dumps(result).encode('utf-8'))
