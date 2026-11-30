# SYNTHETIC bilingual example

Each translation is keyed to the source segment. Page and block locators are evidence metadata, not inferred page numbers.
Source-map canonical SHA-256: `977629b45ae2594c3ff0ed34f58156ed0a2c7e79cad5fcdaf9b18730c84a8606`

## Bilingual segments

### s001

**Evidence:** segment_id=s001; page_start=1; page_end=1; kind=title; source_block_ids=p001-b001

**Source**

Interfacial rheology of hydrogen-bonded hydrogels

**Translation**

氢键水凝胶的界面流变学

**Translation basis**

- Apply the three locked terminology entries; SYNTHETIC example.

### s002

**Evidence:** segment_id=s002; page_start=1; page_end=1; section=Results; kind=paragraph; source_block_ids=p001-b004

**Source**

The hydrogel did not fail at 25 °C, although the storage modulus may decrease by 12.5%. The response follows $G' = G_0(1 + \omega^2)$ [1].

**Translation**

该水凝胶在 25 °C 下并未失效，尽管储能模量可能降低 12.5%。其响应遵循 $G' = G_0(1 + \omega^2)$ [1]。

**Translation basis**

- Preserve did-not, although, and may; retain numeric literals, formula, and citation verbatim.

### s003

**Evidence:** segment_id=s003; page_start=2; page_end=3; section=Results; kind=paragraph; source_block_ids=p002-b006,p003-b001

**Source**

Only sample A was stable at pH 7.0; samples B and C released 0.30 mg and 0.45 mg of dye, respectively (Smith et al., 2020).

**Translation**

仅样品 A 在 pH 7.0 下保持稳定；样品 B 和 C 分别释放 0.30 mg 和 0.45 mg 染料 (Smith et al., 2020)。

**Translation basis**

- Join the two stated cross-page fragments; preserve Only and respectively.

### s004

**Evidence:** segment_id=s004; page_start=3; page_end=3; kind=figure_caption; source_block_ids=p003-b004

**Source**

Figure 2: The control hydrogel shows no dye release at 25 °C.

**Translation**

图 2：对照水凝胶在 25 °C 下无染料释放。

**Translation basis**

- Preserve figure number, negation, temperature, and locked hydrogel term.

### s005

**Evidence:** segment_id=s005; page_start=3; page_end=3; kind=paragraph; source_block_ids=p003-b005

**Source**

The fitted value is $E=mc^2$ [2].

**Translation**

拟合值为 $E=mc^2$ [2]。

**Translation basis**

- Restore the two protected placeholders to their exact raw formula and citation before final QA.

## Terminology ledger

| Status | Source | Locked/proposed target | Evidence segments | Notes |
|---|---|---|---|---|
| locked | interfacial rheology | 界面流变学 | s001 | SYNTHETIC lock for interface demonstration |
| locked | hydrogen-bonded | 氢键 | s001 | Not reported |
| locked | hydrogel | 水凝胶 | s001, s002, s004 | Not reported |
| locked | storage modulus | 储能模量 | s002 | Not reported |
| locked | fitted value | 拟合值 | s005 | Not reported |
