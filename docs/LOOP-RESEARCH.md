# Loop research lane: not run

The goal allowed one optional step once the fixed product was stable: validating the official variable-loop research
model on the reserved port 8231. Any loop control could join production only if measured quality, speed and memory
justified it. That step was considered and not run, because no result could meet that bar.

* **The production runtime has no loop control.**
  * Splash 1.7.7-m1 runs the Inkling-2-Mini family at exactly 3 passes. There is no argument or request field for it.
  * Splash also requires a DFlash2 draft, and the only one (incoai/Inkling-2-Mini-DFlash2) is trained against the
    3-pass target.
  * Production loop controls would therefore need a private Splash patch and a new draft. The goal lists that kind of
    major private runtime maintenance as a hard stop.
* **The research model needs another runtime.**
  * `thinkingmachines/TML-d24-varloop-research@422ff4f8` is identical to Inkling-2-Mini in tensor names, shapes and
    dtypes, with `is_varloop: true`.
  * Only llama.cpp (the ggml-org GGUF conversion) or transformers can run it at a chosen pass count (M0 report,
    section 9).
  * Running either would be a new runtime pin and about 20 GB or more of new downloads. That is research
    infrastructure, not a check on this product.
* **The publisher already measured the trade-off.** The research model's card has a 1-5-pass benchmark table: 1 pass
  is far worse, 2 is worse, and 4-5 are about the same as 3 overall.

So production stays at a fixed 3 passes, and port 8231 stays reserved and never bound. If loop control is wanted later,
it starts as its own research project with its own runtime pin, and needs explicit approval.
