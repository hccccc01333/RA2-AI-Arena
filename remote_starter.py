"""Minimal client example. Start it through arena_client.py."""
from bots.starter import Starter
from sdk import serve

if __name__ == "__main__":
    serve(Starter())
