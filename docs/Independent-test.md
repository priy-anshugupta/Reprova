# Try Reprova on a bug

This is an invitation to try a development branch independently. No registration or telemetry is required. Budget 10–15 minutes after installation. Stop if setup takes longer and record where it stopped.

## Start

Use a disposable directory, Git, uv, Python 3.12 and Docker running Linux containers. Review the code first. Check out the validation branch and note the exact revision.

~~~sh
git clone --single-branch --branch validation/reprova-field-trials https://github.com/priy-anshugupta/Reprova.git
cd Reprova
git rev-parse HEAD
uv tool install .
reprova setup
~~~

If you already have another tool called reprova, use `uv run --locked reprova` from this checkout instead of installing over it. Do not install the unrelated PyPI project called reprova. The initial runner build can download dependencies.

## Task 1 · Review a patch

Start a timer. Run these commands. The third command can intentionally exit with a nonzero code.

~~~sh
reprova demo --change correct --out trial-cart
reprova reproduce --case trial-cart/case.json
reprova verify --case trial-cart/case.json --patch trial-cart/first-only.diff
reprova report
~~~

Open the printed HTML path. Write down whether you would merge the proposed fix, the input that decided it, and one behavior the report cannot establish. Record elapsed time and any workaround.

## Task 2 · Your own example

Choose a non-sensitive bug in a small Python project you know. Use a separate local Git checkout at the original revision. Write down the behavior you expect **before** seeing Reprova's suggestions. Run `reprova init --auto`. Skip any suggestion that does not follow from your requirement. Run `reprova reproduce`, edit the tracked function, then run `reprova verify`. If you prefer working with a patch file use `reprova verify --patch PATH` against the clean original. Compare the report with your normal tests. Keep private code, cases and journals local.

## Feedback form

Copy this form into your own notes. Send only the non-sensitive parts to the maintainer through a channel you agree on. Nothing is submitted automatically.

- Tested commit, operating system and Docker version
- Installation time and time to a review decision
- Decision, decisive input and remaining uncertainty
- Where setup or verification got confusing
- Did the suggested examples reflect the requirement? Which were wrong?
- Did the report change a decision you would have made from normal CI?
- Did Reprova reject a correct change or miss a real failure?
- Would you reuse it on a second change? Did you keep a regression test?

## Maintainer notes

Keep human responses separate from automated checks. Record actual reuse separately from intent. Include abandoned setups and inconclusive reports. Do not publish identities or code without permission. Aim for five independent participants across different repositories before drawing even provisional usability conclusions. No participants have been counted yet.
