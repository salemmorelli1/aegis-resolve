# ADR 002 · Explainable probabilistic linkage

**Decision.** Use a two-class Fellegi–Sunter mixture over candidate pairs. Keep deterministic catalog rules outside the statistical score. A reviewer can inspect both.

## Candidate universe

Within a family, create an inverted index for each normalized maker, series, seven-character part-number stem and complete size/pack combination. Propose a pair if it shares any key. Exclude same-source pairs and disagreements between known sizes or pack quantities. Retain pairs once, in stable row-ID order.

A score estimates a match probability **conditional on selection as a candidate**. Selection changes the nonmatch population. Two random rows and two proposed rows have different chances of agreeing by accident.

## Features and score

Strip punctuation and normalize case. Compare maker, series and material using exact equality, compatibility after a single character deletion, or disagreement. An eight-character part number must match in full for exact agreement. A matching seven-character stem with a missing suffix is compatible. A missing value on either side makes that field contribute zero.

Let $C$ denote candidacy and $M$ a true catalog match. For observed field $j$ and grade $g$, write $m_{jg}=P(\gamma_j=g\mid M,C)$ and $u_{jg}=P(\gamma_j=g\mid \neg M,C)$. With candidate prevalence $\pi$, the working conditional-independence model gives

$$
L_i=\log\frac{\pi}{1-\pi}+
\sum_{j\in O_i}\log\frac{m_{j,\gamma_{ij}}}{u_{j,\gamma_{ij}}},
\qquad p_i=\frac{1}{1+\exp(-L_i)}.
$$

The UI shows each term in natural log units. A compatible spelling can contribute negative evidence if it occurs more often among candidate nonmatches. The size and pack rules have no log-odds weight.

## Fit and feedback

The E step computes the posterior using a stable log-sum expression. Set $r_i=p_i$ for an unreviewed pair. For reviewed pairs set $r_i$ to one for a confirmation or zero for a rejection. These replace the pair's soft assignment.

Use fixed anchor distributions $a^m,a^u$ and weight $s=24$ as pseudocounts. With $I_{ijg}$ denoting an observed grade and $O_{ij}$ denoting an observed field, the regularized M step is

$$
\pi'=\frac{0.25s+\sum_i r_i}{s+n},\quad
m'_{jg}=\frac{s a^m_{jg}+\sum_i r_i I_{ijg}}{s+\sum_i r_i O_{ij}},\quad
u'_{jg}=\frac{s a^u_{jg}+\sum_i(1-r_i) I_{ijg}}{s+\sum_i(1-r_i) O_{ij}}.
$$

The [implementation](../src/aegis_resolve/resolution/fellegi_sunter.py) lists the anchors and starts at those values every time. These are modeling choices. They prevent zero cells and guide class interpretation. The solver combines identical grade vectors into at most 256 patterns and stops when the largest parameter change is below $10^{-7}$ or after 500 iterations. Check the convergence flag in the workspace.

Every saved review refits the model over the same immutable observations, then rebuilds all groups. The UI sorts eligible pairs from 0.45 inclusive to 0.85 exclusive by distance from 0.5. At or above 0.85, automatic grouping still requires [all graph constraints](ADR-001-catalog.md). A confirmed or rejected link has an effective probability of one or zero. Its current fitted probability remains accessible separately.

## Reproducible evaluation

- Generate independent catalog draws using seeds 2026 and 2027. Each synthetic product contributes exactly five rows across the sources. Related variants share a catalog stem. The generator uses different random streams for product design, row IDs and field noise.
- For each textual attribute and part number, the noise parameter is the chance of attempting a perturbation. Operations include missing values, formatting changes, deletions and suffix swaps. The missingness rate on size and pack is $0.65$ times the noise parameter. A 30% setting does not imply that exactly 30% of rows are wrong.
- Fit the initial model on seed 2026 without truth. Select the first 20 actionable pairs in its queue without consulting labels. Reveal only those training labels and refit once. The batch protocol keeps the choice of pairs fixed. The UI updates after each individual decision.
- Score the seed 2027 rows using each frozen model. No holdout feedback, threshold search or test-set refit occurs. The catalogs draw from the same fictional vocabulary. They do not establish performance under a different source distribution.
- The denominator for blocking recall, direct pair recall and group recall includes every true pair, even when blocking excluded it. Group predictions include all unordered pairs within a component. Precision divides true joins by predicted joins. F1 is $2TP/(2TP+FP+FN)$.
- The Brier score averages $(p_i-y_i)^2$ over candidates, before graph constraints. It measures squared probability error. It mixes calibration and discrimination. Counting all unscored pairs as probability zero would make this number look artificially small.

## Limitations

The mixture assumes conditional independence, ignorable missing comparisons and stable sources. Real catalogs can violate all three. Shared rows also make pair outcomes dependent. For uncertainty intervals, resample independent catalog draws or entire product families. A naive interval based on independent candidate pairs would understate uncertainty. A single trial cannot establish a feedback benefit.
