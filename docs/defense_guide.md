# دليل مناقشة مشروع: نظام فحص توافق تجميعات الكمبيوتر (`PC Build Compatibility & Bottleneck Advisor`)

هذا الدليل مخصص لأعضاء الجروب الـ 3 للتحضير للمناقشة أمام الدكتورة / المعيدة بحيث يفهم كل عضو الـ 4 مراحل بالكامل ويقدر يشرح الاستعلامات والقواعد بثقة.

---

## 1. ليه الفكرة دي مناسبة جدًا لـ `Knowledge Graph` ومش مجرد `SQL`؟

تجميع كمبيوتر (`PC Building`) فيه شبكة علاقات متشابكة بين `7` فئات قطع و `5` مفاهيم تقنية مشتركة (`Ontology Nodes`):
- `Socket` (`AM4`, `AM5`, `LGA1700`) بيربط بين `CPU` و `Motherboard` و `Cooler`.
- `MemoryType` (`DDR4`, `DDR5`) بيربط علاقة ثلاثية بين `RAM` و `Motherboard` و `CPU`.
- `FormFactor` (`ATX`, `Micro-ATX`, `Mini-ITX`) بيربط بين `Motherboard` و `Case`.
- `Chipset` (`B550`, `B650`, `B760`, ...) بيربط بين `Motherboard` والـ `CPU` عبر علاقة `NEEDS_BIOS_UPDATE_FOR` (`Multi-hop`).
- `PowerConnector` (`12VHPWR`, `8-pin PCIe`) بيربط بين `GPU` و `PSU`.

**في `Neo4j`:**
- القواعد بتستنتج التوافق أو التعارض بعبور العلاقات (`Pattern Matching`) بدل عشرات الـ `JOIN` المعقدة في `SQL`.
- وكمان النظام مش بس بيقولك "فيه غلط" — ده **بيستنتج تلقائيًا قطع بديلة متوافقة** من الجراف (`Smart Replacement Recommender`)!

---

## 2. المراحل الأربع في المشروع

| المرحلة | الملفات | المخرج |
| --- | --- | --- |
| **Phase 1: Knowledge Graph** | `data/*.csv`, `cypher/schema.cypher`, `cypher/load.cypher`, `cypher/demo_queries.cypher`, `scripts/load_graph.py` | قاعدة بيانات `pcbuilder` على `Neo4j` فيها `41` قطعة، `8` تجميعات، و `5` أنواع `Ontology Nodes` |
| **Phase 2: Inference Engine** | `src/config.py`, `src/rules.py`, `src/engine.py` | `8` قواعد استدلال بـ `Cypher` (`IR-01` إلى `IR-08`) + محرك ترشيح البدائل + أولوية القرار |
| **Phase 3: Python Integration** | `src/db.py`, `src/engine.py`, `tests/test_engine.py` | ربط `Neo4j` بـ `Python`، كاش للـ `driver`، معالجة أخطاء نظيفة، و `12` اختبار `pytest` |
| **Phase 4: Streamlit UI** | `app.py` | واجهة بـ `2` Tab: فحص التجميعات الجاهزة + **مُجمّع تفاعلي مخصص (`Custom PC Builder`)** + رسم الجراف الملون لايف |

---

## 3. شرح قواعد الاستدلال الـ 8 (`src/rules.py`)

كل القواعد مكتوبة بـ **Parameterized Cypher** (`$component_ids`, `$safety_margin`, `$tier_gap`, `$budget`) — مفيش أي `string concatenation`.

1. **`IR-01` — توافق السوكيت (`Socket Match` — `ERROR`)**:
   - بيتأكد إن فيه مسار مشترك `(cpu)-[:USES_SOCKET]->(s:Socket)<-[:USES_SOCKET]-(mb)`. لو مفيش (`NOT EXISTS`) بيرفض ويذكر سوكيت كل قطعة.
2. **`IR-02` — توافق الرام الثلاثي (`3-Way Memory Match` — `ERROR`)**:
   - بيتحقق إن نوع الرام (`DDR4`/`DDR5`) مطابق للـ `Motherboard` وكمان مدعوم من الـ `CPU` (بعض معالجات `Intel 14th Gen` بتدعم `DDR4` و `DDR5`، بينما `Ryzen 7000/9000` بتدعم `DDR5` فقط!).
3. **`IR-03` — توافق المبرد وقدرة التبريد (`Cooler Check` — `ERROR` / `WARNING`)**:
   - لو المبرد مش بيدعم سوكيت الـ `CPU` -> `ERROR`.
   - لو قدرة التبريد `cooler.max_tdp < cpu.tdp` -> `WARNING` (خطر سخونة).
4. **`IR-04` — التوافق الفيزيائي للكيس (`Physical Fit` — `ERROR`)**:
   - هل الـ `Case` بيدعم مقاس اللوحة الأم (`SUPPORTS_FORM_FACTOR`)؟
   - وهل طول كارت الشاشة `gpu.length_mm <= case.max_gpu_mm`؟
5. **`IR-05` — الباور سبلاي وكابل الطاقة (`Power Supply & 12VHPWR` — `ERROR` / `WARNING`)**:
   - بيجمع الـ `TDP` لكل القطع + `60W` (`overhead`) ويضرب في `1.25` (هامش أمان `25%`).
   - لو `psu.wattage < peak_w` -> `ERROR`، ولو أقل من الهامش الآمن -> `WARNING`.
   - وكمان بيتحقق عبر الجراف إن كابل `12VHPWR` المطلوب لكروت `RTX 4070 Super / 4080 / 4090` موجود في الـ `PSU` (`PROVIDES_CONNECTOR`).
6. **`IR-06` — كشف عنق الزجاجة (`Bottleneck Detection` — `WARNING`)**:
   - بيقارن فئة أداء المعالج (`CPU.tier`) بفئة كارت الشاشة (`GPU.tier` من `1` لـ `5`) — لو الفرق `>= 2` بيحذر من `CPU Bottleneck` أو `GPU Bottleneck` في الألعاب.
7. **`IR-07` — تحديث الـ `BIOS` (`Multi-hop Chipset Dependency` — `WARNING`)**:
   - مسار متعدد الخطوات: `(mb)-[:USES_CHIPSET]->(ch:Chipset)-[:NEEDS_BIOS_UPDATE_FOR]->(cpu)` — زي `B550` مع `Ryzen 7 5700X3D` أو `B650` مع `Ryzen 7 9700X`.
8. **`IR-08` — فحص الميزانية (`Budget Check` — `WARNING`)**:
   - بيجمع أسعار القطع ويقارنها بالميزانية المستهدفة (`budget`).

**أولوية القرار (`decide_build_status`):**
`INCOMPATIBLE` (أي `ERROR`) > `COMPATIBLE_WITH_WARNINGS` (أي `WARNING`) > `COMPATIBLE`.

---

## 4. سيناريو العرض العملي في المناقشة (`Demo Script`)

1. **ابدأ بـ `Neo4j Desktop` (قاعدة بيانات `pcbuilder`)**:
   - شغل استعلام رقم `4` من `cypher/demo_queries.cypher` على **`B002`** عشان الدكتورة تشوف بعينها إن الـ `CPU` رايح لـ `LGA1700` والـ `Motherboard` رايحة لـ `AM5` في رسم الجراف!
2. **افتح واجهة `Streamlit`**:
   - **حالة `B001`**: تجميعة متوازنة `100%` -> **`COMPATIBLE`** باللون الأخضر وكل العقد في الرسم خضراء.
   - **حالة `B002`**: أخطاء `IR-01` (`LGA1700` vs `AM5`) + `IR-02` (`DDR4` vs `DDR5`) + `IR-03` (مبرد `AM4` فقط) -> شوف قسم **`Smart Compatible Replacement Recommendations`** اللي بيرشح تلقائيًا لوحات `LGA1700` ورامات `DDR5` ومبردات متوافقة!
   - **حالة `B003`**: كارت `RTX 4090` (`358mm`, `450W`, `12VHPWR`) في كيس `Mini-ITX` (`310mm`) وباور `550W` -> يكشف `4` مشاكل دفعة واحدة (`IR-04` + `IR-05`) ويرشح كيس `ATX` وباور `ATX 3.0` (`850W/1000W`)!
   - **حالة `B004` و `B005`**: يكشف `CPU Bottleneck` (`i3-12100F` + `RTX 4080 Super`)، الميزانية، حرارة المبرد (`65W < 105W`)، وتحديث الـ `BIOS` (`B550 -> 5700X3D`).
   - **المفاجأة في آخر العرض (`Interactive Custom PC Builder` Tab)**: اسأل الدكتورة تختار أي قطع بنفسها واضغط **`Analyze Custom Build`** عشان تشوف المحرك والرسم البياني شغالين لايف على أي تجميعة جديدة!

---

## 5. أسئلة متوقعة في المناقشة

- **س: إزاي النظام بيرشح بدائل متوافقة بدون ما تكون مكتوبة `Hard-coded`؟**
  - **ج:** بنمشي على نفس الـ `Ontology Nodes` في `Neo4j`! مثلًا عشان نرشح `Motherboard` بديلة، بنجيب الـ `Socket` بتاع الـ `CPU` المختار والـ `MemoryType` بتاع الـ `RAM` والـ `FormFactor` المدعوم من الـ `Case`، وندور في الجراف على أي `Motherboard` متصلة بنفس العقد دي وترتيبها حسب السعر.
- **س: ليه استخدمتوا `$component_ids` كـ `Parameter` بدل `$build_id` بس؟**
  - **ج:** عشان نفس قواعد `Cypher` في `src/rules.py` تشتغل سواء على تجميعة محفوظة في `Neo4j` (`Preset Build`) أو على تجميعة جديدة بيختارها المستخدم لايف في الـ `Custom PC Builder` من غير ما نضطر نكتب بيانات مؤقتة في قاعدة البيانات.
