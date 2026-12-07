Fix chunks in this api misuse task. It must satisfy chunks([1, 2, 3], 2) == [[1, 2], [3]]. Preserve the public function signature and standard-library-only behavior.
