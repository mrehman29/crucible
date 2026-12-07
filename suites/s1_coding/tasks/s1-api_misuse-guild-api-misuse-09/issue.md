Fix unique in this api misuse task. It must satisfy unique([1, 1, 2]) == [1, 2]. Preserve the public function signature and standard-library-only behavior.
