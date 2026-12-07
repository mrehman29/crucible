Fix asyncio.run in this concurrency task. It must satisfy asyncio.run(async_values([1, 2])) == [1, 2]. Preserve the public function signature and standard-library-only behavior.
