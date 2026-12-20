"""Bounded public-data cache and same-query singleflight, no new infrastructure."""
import asyncio,time
from collections import OrderedDict

class PublicCache:
    def __init__(self,limit=192):self.values=OrderedDict();self.pending={};self.limit=limit
    async def get(self,key,loader,ttl=900):
        cached=self.values.get(key)
        if cached and cached[0]>time.monotonic():
            self.values.move_to_end(key);return cached[1],True
        task=self.pending.get(key)
        if task is None:
            async def load():
                value=await loader()
                self.values[key]=(time.monotonic()+(ttl if value else 20),value)
                while len(self.values)>self.limit:self.values.popitem(last=False)
                return value
            task=asyncio.create_task(load());self.pending[key]=task
            task.add_done_callback(lambda done:self.pending.pop(key,None))
        return await asyncio.shield(task),False
