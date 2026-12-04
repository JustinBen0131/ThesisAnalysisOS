# Gaussian coherence of the four twists for \(Q=8,\ d=7\)

Under the manuscript's primitive Dirichlet zero-location input for the four characters below, the normalized positive twist measure has the following Gaussian mean squares. Both full-coherence columns include the residual spectrum.

| Window width \(T\) | Retained contribution \(K_S(T)\) | Full \(K(T)\) using only omitted pair mass | Full \(K(T)\) using the Gaussian norm |
| ---: | ---: | ---: | ---: |
| 1 | [0.14248729, 0.14248731] | [0.14248729, 0.21442975] | **[0.14248729, 0.17149328]** |
| 4 | [0.09328595, 0.09328597] | [0.09328595, 0.16522840] | **[0.09328595, 0.11701193]** |
| 16 | [0.06644603, 0.06644606] | [0.06644603, 0.13838850] | **[0.06644603, 0.08667953]** |

Widening the window from 1 to 4 lowers the coherence by at least 0.02547536. Widening it from 4 to 16 lowers it by at least 0.00660642. The readback includes 498 signed occurrences, accounting for between 0.9633574414 and 0.9633574542 of the full probability. The conclusion concerns the positive spectral measure for the single auxiliary conductor \(d=7\). The base characters enter the signed prime-count observable separately.

## Characters and full normalization

Multiply the primitive representatives with discriminants \(1,-4,8,-8\), in the original control's order, by \(\chi_{-7}\). The replay enumerates all Conrey labels coprime to the proposed modulus, selects real primitive nonprincipal characters of that conductor, and matches every residue value against the product. In particular it distinguishes the two characters of conductor 56.

| Base discriminant | Twist discriminant | Conductor and Conrey label | Parity \(\kappa\) | Positive brackets | Raw total \(W_\chi\), abbreviated |
| ---: | ---: | --- | ---: | ---: | ---: |
| 1 | −7 | 7.6 | 1 | 45 | 0.25523597829… |
| −4 | 28 | 28.27 | 0 | 62 | 0.57274542031… |
| 8 | −56 | 56.13 | 1 | 71 | 1.09632076908… |
| −8 | 56 | 56.27 | 0 | 71 | 1.05678826501… |

Assume every nontrivial zero of each listed \(L(s,\chi)\) has the form \(1/2+i\gamma\). With multiplicity and both signs,

\[
W_\chi=\sum_\gamma\frac1{1/4+\gamma^2}
=\log(q/\pi)+\psi((1+\kappa)/2)+2\operatorname{Re}\frac{L'}{L}(1,\chi).
\]

Indeed, the completed primitive nonprincipal function
\(\Lambda(s,\chi)=(q/\pi)^{(s+\kappa)/2}\Gamma((s+\kappa)/2)L(s,\chi)\)
is entire of order one. Its functional equation and reality give an even or odd centered function. Pairing the opposite ordinates in its Hadamard product leaves a constant times \(z^m\prod_{\gamma>0}(1+z^2/\gamma^2)\), where \(z=s-1/2\) and \(m\) is the central multiplicity. The quadratic factors converge locally uniformly, and symmetry forces the linear exponential prefactor to be constant. Taking twice the logarithmic derivative at \(z=1/2\) gives the displayed sum, including \(4m\) if a central zero occurs. Direct differentiation of the completed function gives the right side. FLINT evaluates \(L(1,\chi)\) and \(L'(1,\chi)\) together as the first two coefficients of \(L(1+x,\chi)\).

The raw sum \(W=\sum_\chi W_\chi\) is in [2.98109043270978364138, 2.98109043270978364139]. The arithmetic measure has total \(B_d=W/\varphi(8)=W/4\) in [0.74527260817744591034, 0.74527260817744591035]. After dividing by \(B_d\), a single occurrence has probability \(p_\gamma=1/((1/4+\gamma^2)W)\).

## What the brackets prove

The archive contains 2,809 floating proposals across all eight original character rows. The four twist rows contain 325, 413, 457 and 457 positive proposals. Extracting their existing ordinates below 80 gives 249 positive rational brackets of width \(2\times10^{-8}\). They are pairwise disjoint within each character. For every bracket the replay evaluates that character's real, continuous Hardy \(Z\)-function at both exact rational endpoints with opposite strictly certified signs. It also checks both endpoints of every reflected negative bracket. Thus at least one positive zero lies in each bracket, and reality supplies its conjugate. The 996 endpoint values and the frequency and weight intervals can be inspected individually in the certificate.

Select one such conjugate pair per positive bracket. Every selection has the asserted bounds. Additional multiplicity, central zeros and unobserved ordinates are accommodated in the residual positive measure. Coincident ordinates from different character labels contribute all mixed pairs in the Gaussian sum. The sign witnesses themselves establish their critical-line zero occurrences unconditionally. The full normalization uses the stated zero-location input.

## Why a partial list encloses the full answer

Let \(\nu=S+R\) be the normalized twist measure split into selected occurrences and the residual positive measure. Write \(\eta=R(\mathbb R)\) and \(\phi_\nu(u)=\int e^{i\gamma u}\,d\nu(\gamma)\). For \(U\sim N(0,T^2)\),

\[
K(T)=\mathbb E|\phi_\nu(U)|^2
=\iint e^{-T^2(\gamma-\lambda)^2/2}\,d\nu(\gamma)d\nu(\lambda).
\]

The selected part \(K_S\) uses the original weights. The Gaussian kernel lies between zero and one, so the discarded terms lie between zero and \(2(1-\eta)\eta+\eta^2=2\eta-\eta^2\). From the full mass and selected weights we obtain \(\eta<0.03664255851\) and \(2\eta-\eta^2<0.07194243992\).

For a tighter upper bound, \(|\phi_R(u)|\le\eta\) at every \(u\). The triangle inequality in \(L^2(N(0,T^2))\) gives

\[
K_S(T)\ \le\ K(T)\ \le\ \bigl(\sqrt{K_S(T)}+\eta\bigr)^2.
\]

All frequency, weight, kernel and sum operations use outward-rounded real balls. The primary sum folds conjugates and ordered-pair symmetry. The separate readback check expands all 498 signed occurrences and recomputes each weight from its frequency and the full raw mass. It sums all 123,753 unordered pairs of distinct occurrences in each window, with the diagonal added exactly in frequency.

## Reproduce

The files in this directory travel together. Python with python-flint 0.9.0 and FLINT 3.6.0 reproduces the saved certificate. From this directory run the following commands in the FLINT environment.

~~~sh
python certificate.py --verify certificate.json
python audit_readback.py certificate.json
~~~

The first command recomputes the four full masses, all signed Hardy endpoint enclosures, weights and Gaussian sums from the supplied rational endpoints in `candidates.json`. It compares every saved field at 128 bits. The second reads the saved decimal intervals and verifies all three reported bounds at 192 bits through the explicit signed sum. Initial generation took 1.439 s. Complete replay took 1.452 s, and the signed-list check took 0.268 s on the test Mac. These are wall times for the small control.

To reproduce the historical selection from the archived numerical proposals, use NumPy and the four files in the sibling proposal-inputs directory.

~~~sh
python extract_candidates.py ../proposal-inputs reproduced.json
cmp candidates.json reproduced.json
~~~

The extractor checks the four original SHA-256 values below and validates the source row lengths and signs. Re-extraction reproduced the portable input byte for byte.

~~~text
33771feeed9464714921cb3ed3c81f4042e775251c8265e23e030fb8d66b8279  echo_toy_zeros.npz
4193f77d2daa68ed71e34c5463a3b904f745d526de7215d25c338a4964caa899  echo_toy.json
a733e219197011fcf47fa02ded801c48a21bdbf6d0f4a9771356b5bbae17ae76  echo_check.py
5146ba13589d8fc4de44cb23229c2c8ef0bffbe33be8b0e2cdddbeb2628ca1a6  silence_principle.py
~~~

The coefficient normalization and the positive residual bound are derived above. The portable input and verified result are pinned in the publication manifest.
