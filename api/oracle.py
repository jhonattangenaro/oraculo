import json
import asyncio
import aiohttp
from http.server import BaseHTTPRequestHandler

# Lista de las 15 monedas más negociadas en futuros USDT como respaldo
TICKERS = [
    "btcusdt", "ethusdt", "solusdt", "bnbusdt", "xrpusdt", 
    "adausdt", "dogeusdt", "dotusdt", "linkusdt", "avaxusdt",
    "maticusdt", "shibusdt", "trxusdt", "ltcusdt", "nearusdt"
]

async def fetch_order_book(session, ticker):
    """Consulta el libro de órdenes mediante peticiones HTTP convencionales"""
    url = f"https://fapi.binance.com/fapi/v1/depth?symbol={ticker.upper()}&limit=20"
    try:
        async with session.get(url, timeout=5) as response:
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
            "ticker": ticker.upper(), 
            "distance": dist_ask, 
            "shock_point": max_ask[0], 
            "type": "SHORT", 
            "stop_loss": round(max_ask[0] * 1.005, 4), 
            "target": round(max_ask[0] * 0.985, 4)
        }
    else:
        return {
            "ticker": ticker.upper(), 
            "distance": dist_bid, 
            "shock_point": max_bid[0], 
            "type": "LONG", 
            "stop_loss": round(max_bid[0] * 0.995, 4), 
            "target": round(max_bid[0] * 1.015, 4)
        }

async def process_all():
    async with aiohttp.ClientSession() as session:
        tasks = [fetch_order_book(session, t) for t in TICKERS]
        results = await asyncio.gather(*tasks)
        
        oracle_data = []
        for ticker, asks, bids in results:
            analysis = analyze_order_book(ticker, asks, bids)
            if analysis:
                oracle_data.append(analysis)
                
        longs = sorted([item for item in oracle_data if item["type"] == "LONG"], key=lambda x: x["distance"])
        shorts = sorted([item for item in oracle_data if item["type"] == "SHORT"], key=lambda x: x["distance"])
        return {"longs": longs, "shorts": shorts}

class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        
        # Ejecución controlada del bucle asíncrono
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        result = loop.run_until_complete(process_all())
        loop.close()
        
        self.wfile.write(json.dumps(result).encode('utf-8'))