import json
import asyncio
import aiohttp
from urllib.parse import urlparse, parse_qs
from http.server import BaseHTTPRequestHandler

async def fetch_order_book(session, ticker):
    """Consulta el libro de órdenes de una moneda específica de forma rápida"""
    url = f"https://fapi.binance.com/fapi/v1/depth?symbol={ticker.upper()}&limit=20"
    headers = {'User-Agent': 'Mozilla/5.0'}
    try:
        async with session.get(url, headers=headers, timeout=3) as response:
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

async def process_selected_tickers(tickers):
    async with aiohttp.ClientSession() as session:
        # Consultar en paralelo solo las monedas que el front filtró
        tasks = [fetch_order_book(session, t) for t in tickers]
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
        
        # Extraer los tickers de los parámetros de la URL (?tickers=BTCUSDT,ETHUSDT...)
        query_components = parse_qs(urlparse(self.path).query)
        tickers_param = query_components.get('tickers', [''])
        
        if tickers_param[0]:
            tickers_list = tickers_param[0].split(',')
        else:
            tickers_list = []
            
        if not tickers_list:
            self.wfile.write(json.dumps({"longs": [], "shorts": []}).encode('utf-8'))
            return
            
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        result = loop.run_until_complete(process_selected_tickers(tickers_list))
        loop.close()
        
        self.wfile.write(json.dumps(result).encode('utf-8'))
