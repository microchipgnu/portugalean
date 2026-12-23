# Extended Lean coverage (opt-in)

The published report and default offline run cover the original nine
instruments. This second, independent run adds two consolidated instruments
from the same date, without changing that report, the resolver, or any of the
review verdicts.

| Additional instrument | Published act | Consolidated source |
|---|---|---|
| Código dos Contratos Públicos (CCP) | [Decreto-Lei n.º 18/2008](https://diariodarepublica.pt/dr/detalhe/decreto-lei/18-2008-248178) | [DRE consolidation](https://diariodarepublica.pt/dr/legislacao-consolidada/decreto-lei/2008-34455475) |
| Código do Imposto do Selo (CIS) | [Lei n.º 150/99](https://diariodarepublica.pt/dr/detalhe/lei/150-1999-571194) | [DRE consolidation](https://diariodarepublica.pt/dr/legislacao-consolidada/lei/1999-34540175) |

The expanded run uses the existing resolver, generator and kernel/axiom checks. As a
concrete example, the citation in [CIRS artigo 45.º, n.º 3](https://diariodarepublica.pt/dr/legislacao-consolidada/lei/2014-70048167-185585807)
now has an encoded target in the CIS annex (artigo 6.º, alínea e)); the original
nine-instrument run did not have that target in its data. This run checks
structural cross-references in the 2026-12-10 snapshot, not legal interpretation
or whether a provision is still in force today.

## Reproduce

Download `snapshot-2026-12-10.tar` from the
[project's data release](https://github.com/microchipgnu/portugalean/releases/tag/data-2026-12-10).
With Python and the project's pinned Lean toolchain installed, run:

```sh
LEAN_NUM_THREADS=2 python3 scripts/check_extended_corpus.py /path/to/snapshot-2026-12-10.tar
```

The runner pins and checks the published archive checksum, copies the selected
instrument, provision, amendment and issue rows without editing them, and keeps
the baseline catalog. The normal importer checks the resulting provisions
against each instrument's own content hash. No DRE access is needed. The
generated Lean files, verification manifest and axiom audit record go to the
new directory `build/extended-coverage/` (or a new directory passed as `--out`).
The ordinary snapshot, reports, and CI remain untouched.

## Coverage in this run

| Scope | Lean-encoded provisions | Lean-checked target references |
|---|---:|---:|
| CCP | 3,420 | 1,302 |
| CIS | 519 | 142 |
| Original nine | 27,205 | 9,436 |
| Expanded eleven | 31,144 | 10,898 |

The per-instrument rows count references **by target**, so the total expansion
also captures additional citations to the original instruments from the two
added instruments. Out-of-scope targets, unsupported forms and ambiguous
references are not counted as kernel-checked references. The full release is
used as a source of inputs; this command does not claim to verify its entire
corpus.
