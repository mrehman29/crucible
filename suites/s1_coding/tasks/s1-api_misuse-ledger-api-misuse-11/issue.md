Fix rotate in this api misuse task. It must satisfy rotate([1, 2, 3], 1) == [3, 1, 2]. Preserve the public function signature and standard-library-only behavior.
