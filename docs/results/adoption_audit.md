# Q2 Behavioral Adoption Audit (Retrieval -> Declaration -> AST -> Changed Cells)

| exp | task | group | rep | code_hash | retrieval_mode | memories | adoption_summary | changed_cells | false_edits | EDR |
|---|---|---|---|---|---|---|---|---|---|---|
| evolve | flights_2 | C | 1 | `a54e12566b9c` | embedding+bm25+feature | mem_c9ce7aef76@v1,mem_ef7467c8b3@v1 | mem_c9ce7aef76:ADOPTED/OK(ast:filters_empty_literal); mem_ef7467c8b3:ADOPTED/OK(ast:filters_empty_literal,ast:format_or_regex) | 47 | 8 | 0.0699 |
| evolve | beers_2 | C | 1 | `12156724ccae` | embedding+bm25+feature | mem_63e99b1f56@v1,mem_aa1784cabf@v1 | mem_63e99b1f56:ADOPTED/OK(ast:format_or_regex); mem_aa1784cabf:ADOPTED/OK(ast:uses_groupby) | 169 | 36 | 0.2519 |
| evolve | soccer1k_2 | C | 1 | `13c80dc9ef2a` | embedding+bm25+feature | mem_c9ce7aef76@v1,mem_aa1784cabf@v1 | mem_c9ce7aef76:ADOPTED/NO(); mem_aa1784cabf:ADOPTED/OK(ast:uses_groupby,skill_fn:_mode) | 113 | 3 | 0.3226 |
| evolve | tax1k_2 | C | 1 | `fcef48e36f08` | embedding+bm25+feature | mem_c9ce7aef76@v1,mem_aa1784cabf@v1 | mem_c9ce7aef76:ADOPTED/NO(); mem_aa1784cabf:ADOPTED/OK(ast:uses_groupby,skill_fn:_mode) | 304 | 29 | 0.5500 |
| test1 | rayyan_orig | A | 2 | `f43285150738` | none | none | none | 2444 | 2433 | -1.6163 |
| test1 | rayyan_orig | C | 1 | `7500bac39c28` | embedding+bm25+feature | mem_c9ce7aef76@v1,mem_aa1784cabf@v1 | mem_c9ce7aef76:ADOPTED/NO(); mem_aa1784cabf:ADOPTED/OK(ast:uses_groupby,skill_fn:_mode) | 1514 | 1503 | -0.7704 |
| test1 | rayyan_orig | B | 1 | `17b65fcd998b` | embedding+bm25+feature | mem_c9ce7aef76@v1,mem_aa1784cabf@v1 | mem_c9ce7aef76:ADOPTED/OK(ast:filters_empty_literal); mem_aa1784cabf:SKIPPED/NO(ast:filters_empty_literal,ast:uses_groupby) | 1583 | 1572 | -0.8097 |
| test1 | rayyan_orig | A | 1 | `d116d0398dd7` | none | none | none | 207 | 196 | -0.1863 |
| test1 | rayyan_orig | A | 3 | `0be5015c1b37` | none | none | none | 0 | None | N/A |
| test1 | rayyan_orig | B | 2 | `6ce577fb24d5` | embedding+bm25+feature | mem_c9ce7aef76@v1,mem_aa1784cabf@v1 | mem_c9ce7aef76:ADOPTED/NO(); mem_aa1784cabf:ADOPTED/OK(ast:uses_groupby,skill_fn:_mode) | 198 | 187 | -0.1772 |
| test1 | rayyan_orig | C | 2 | `924d88a2fb32` | embedding+bm25+feature | mem_c9ce7aef76@v1,mem_aa1784cabf@v1 | mem_c9ce7aef76:ADOPTED/OK(ast:filters_empty_literal); mem_aa1784cabf:ADOPTED/OK(ast:filters_empty_literal,ast:uses_groupby) | 713 | 710 | -0.7019 |
| test1 | rayyan_orig | B | 3 | `708a500c9a87` | embedding+bm25+feature | mem_c9ce7aef76@v1,mem_aa1784cabf@v1 | mem_c9ce7aef76:ADOPTED/NO(); mem_aa1784cabf:SKIPPED/NO(ast:uses_groupby) | 2465 | 2454 | -1.6365 |
| test1 | rayyan_orig | C | 3 | `186028801ace` | embedding+bm25+feature | mem_c9ce7aef76@v1,mem_aa1784cabf@v1 | mem_c9ce7aef76:ADOPTED/OK(ast:filters_empty_literal); mem_aa1784cabf:SKIPPED/NO(ast:filters_empty_literal) | 730 | 730 | -0.7251 |
| test1 | beers_1.5 | A | 1 | `54274ac6e7f2` | none | none | none | 107 | 3 | 0.2371 |
| test1 | beers_1.5 | B | 1 | `bcfdc5350ae1` | embedding+bm25+feature | mem_63e99b1f56@v1,mem_aa1784cabf@v1 | mem_63e99b1f56:ADOPTED/OK(ast:format_or_regex); mem_aa1784cabf:ADOPTED/OK(ast:uses_groupby,skill_fn:_mode) | 104 | 0 | 0.2441 |
| test1 | beers_1.5 | C | 1 | `77c666d11020` | embedding+bm25+feature | mem_63e99b1f56@v1,mem_aa1784cabf@v1 | mem_63e99b1f56:ADOPTED/OK(ast:format_or_regex); mem_aa1784cabf:ADOPTED/OK(ast:uses_groupby,skill_fn:_mode) | 138 | 34 | 0.2418 |
| test1 | beers_1.5 | A | 2 | `beeb1adca7be` | none | none | none | 309 | 14 | 0.6714 |
| test1 | beers_1.5 | C | 2 | `926e3d331fe7` | embedding+bm25+feature | mem_63e99b1f56@v1,mem_aa1784cabf@v1 | mem_63e99b1f56:ADOPTED/OK(ast:filters_empty_literal); mem_aa1784cabf:ADOPTED/OK(ast:filters_empty_literal,ast:uses_groupby) | 105 | 1 | 0.2418 |
| test1 | beers_1.5 | A | 3 | `00615d15fa8c` | none | none | none | 307 | 12 | 0.6761 |
| test1 | beers_1.5 | B | 2 | `9e4524763afa` | embedding+bm25+feature | mem_63e99b1f56@v1,mem_aa1784cabf@v1 | mem_63e99b1f56:ADOPTED/OK(ast:filters_empty_literal,ast:format_or_regex); mem_aa1784cabf:ADOPTED/OK(ast:filters_empty_literal,ast:uses_groupby,skill_fn:_mode) | 104 | 0 | 0.2441 |
| test1 | beers_1.5 | C | 3 | `9fc91ee66b8c` | embedding+bm25+feature | mem_63e99b1f56@v1,mem_aa1784cabf@v1 | mem_63e99b1f56:ADOPTED/OK(ast:filters_empty_literal); mem_aa1784cabf:ADOPTED/OK(ast:filters_empty_literal,ast:uses_groupby,skill_fn:_mode) | 104 | 0 | 0.2441 |
| test1 | beers_1.5 | B | 3 | `78f2b7d88e73` | embedding+bm25+feature | mem_63e99b1f56@v1,mem_aa1784cabf@v1 | mem_63e99b1f56:ADOPTED/OK(ast:filters_empty_literal,ast:format_or_regex); mem_aa1784cabf:ADOPTED/OK(ast:filters_empty_literal,ast:uses_groupby) | 104 | 0 | 0.2441 |
| test2 | rayyan_1 | A | 2 | `e590da778559` | none | none | none | 467 | 451 | -4.2376 |
| test2 | rayyan_1 | B | 2 | `96dd40bcb879` | embedding+bm25+feature | mem_c9ce7aef76@v1,mem_aa1784cabf@v1 | mem_c9ce7aef76:ADOPTED/NO(); mem_aa1784cabf:ADOPTED/OK(ast:uses_groupby,skill_fn:_mode) | 1106 | 1100 | -10.6436 |
| test2 | rayyan_1 | B | 1 | `7aa5527c10ee` | embedding+bm25+feature | mem_c9ce7aef76@v1,mem_aa1784cabf@v1 | mem_c9ce7aef76:ADOPTED/OK(ast:filters_empty_literal); mem_aa1784cabf:SKIPPED/NO(ast:filters_empty_literal) | 1246 | 1243 | -12.2277 |
| test2 | rayyan_1 | C | 1 | `87954f905afd` | embedding+bm25+feature | mem_63e99b1f56@v1,mem_aa1784cabf@v2 | mem_63e99b1f56:ADOPTED/OK(ast:format_or_regex); mem_aa1784cabf:SKIPPED/NO() | 1170 | 1167 | -11.5248 |
| test2 | rayyan_1 | A | 1 | `b5101fbcc283` | none | none | none | 2561 | 2545 | -24.9901 |
| test2 | rayyan_1 | C | 2 | `db195db3d529` | embedding+bm25+feature | mem_63e99b1f56@v1,mem_aa1784cabf@v2 | mem_63e99b1f56:ADOPTED/OK(ast:filters_empty_literal,ast:format_or_regex); mem_aa1784cabf:SKIPPED/NO(ast:filters_empty_literal) | 1686 | 1667 | -16.2574 |
| test2 | rayyan_1 | A | 3 | `6e14ed3423f8` | none | none | none | 1349 | 1335 | -12.8218 |
| test2 | rayyan_2 | A | 1 | `1e8b7cbc0bc7` | none | none | none | 1316 | 1301 | -7.9130 |
| test2 | rayyan_1 | B | 3 | `64678b5bcaa4` | embedding+bm25+feature | mem_c9ce7aef76@v1,mem_aa1784cabf@v1 | mem_c9ce7aef76:ADOPTED/OK(ast:filters_empty_literal); mem_aa1784cabf:SKIPPED/NO(ast:filters_empty_literal,ast:uses_groupby) | 1181 | 1167 | -11.4158 |
| test2 | rayyan_1 | C | 3 | `1c890ec01346` | embedding+bm25+feature | mem_63e99b1f56@v1,mem_aa1784cabf@v2 | mem_63e99b1f56:ADOPTED/OK(ast:filters_empty_literal,ast:format_or_regex); mem_aa1784cabf:ADOPTED/OK(ast:filters_empty_literal) | 1345 | 1329 | -12.9505 |
| test2 | rayyan_2 | A | 2 | `62cb92bdc2eb` | none | none | none | 1214 | 1202 | -7.3168 |
| test2 | rayyan_2 | B | 1 | `64c958bc2bca` | embedding+bm25+feature | mem_c9ce7aef76@v1,mem_aa1784cabf@v1 | mem_c9ce7aef76:ADOPTED/OK(ast:filters_empty_literal); mem_aa1784cabf:ADOPTED/OK(ast:filters_empty_literal,ast:uses_groupby) | 1663 | 1652 | -10.1242 |
| test2 | rayyan_2 | C | 2 | `8a6c261d06d2` | embedding+bm25+feature | mem_63e99b1f56@v1,mem_aa1784cabf@v2 | mem_63e99b1f56:ADOPTED/OK(ast:filters_empty_literal,ast:format_or_regex); mem_aa1784cabf:SKIPPED/NO(ast:filters_empty_literal,ast:uses_groupby) | 225 | 216 | -1.2857 |
| test2 | rayyan_2 | B | 2 | `a4aea1344d1b` | embedding+bm25+feature | mem_c9ce7aef76@v1,mem_aa1784cabf@v1 | mem_c9ce7aef76:ADOPTED/OK(ast:filters_empty_literal); mem_aa1784cabf:SKIPPED/NO(ast:filters_empty_literal,ast:uses_groupby) | 1283 | 1278 | -7.8385 |
| test2 | rayyan_2 | C | 1 | `150036935366` | embedding+bm25+feature | mem_63e99b1f56@v1,mem_aa1784cabf@v2 | mem_63e99b1f56:ADOPTED/OK(ast:format_or_regex); mem_aa1784cabf:SKIPPED/NO(ast:uses_groupby) | 1126 | 1117 | -6.8820 |
| test2 | rayyan_2 | C | 3 | `fa19e549eeb2` | embedding+bm25+feature | mem_63e99b1f56@v1,mem_aa1784cabf@v2 | mem_63e99b1f56:ADOPTED/OK(ast:filters_empty_literal,ast:format_or_regex); mem_aa1784cabf:ADOPTED/OK(ast:filters_empty_literal,ast:uses_groupby) | 1259 | 1248 | -7.6149 |
| test2 | rayyan_2 | A | 3 | `45572020ce57` | none | none | none | 1238 | 1229 | -7.5776 |
| test2 | rayyan_2 | B | 3 | `8d43a8acbb6a` | embedding+bm25+feature | mem_c9ce7aef76@v1,mem_aa1784cabf@v1 | mem_c9ce7aef76:ADOPTED/OK(ast:filters_empty_literal); mem_aa1784cabf:SKIPPED/NO(ast:filters_empty_literal,ast:uses_groupby) | 1632 | 1619 | -9.9068 |