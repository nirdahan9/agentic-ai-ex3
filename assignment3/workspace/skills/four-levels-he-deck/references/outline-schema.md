# מבנה `outline.json`

כל השדות חובה, ושדה לא מוכר נדחה. הדוגמאות כאן הן בנושא אחר (ספרייה עירונית) ומראות מבנה בלבד: אין להעתיק מהן תוכן.

## השורש
| שדה | ערך |
|---|---|
| `deck_title` | שם המצגת |
| `language` | `"he"` |
| `scenario` | התרחיש המשותף, במשפט אחד |
| `slides` | רשימת השקופיות, לפי הסדר |

## כל שקופית
| שדה | ערך |
|---|---|
| `id` | מזהה ייחודי: אותיות באנגלית, ספרות, `-` ו-`_` |
| `title` | כותרת |
| `section` | `opening`, `building_blocks`, `orchestration`, `agent`, `harness`, `comparison`, `process` או `closing` |
| `kind` | סוג התבנית: אחד משמונת הסוגים שבהמשך |
| `notes` | הערות מרצה בעברית |
| `source_ids` | רשימה של מזהי מקורות, לפחות אחד |
| `content` | השדות לפי `kind` |

```json
{
  "id": "lib-01",
  "title": "איך משאילים ספר",
  "section": "opening",
  "kind": "bullets",
  "notes": "הסבר קצר של המרצה...",
  "source_ids": ["LAB1"],
  "content": {"purpose": "explain", "bullets": ["מחפשים בקטלוג", "ניגשים לדלפק", "מחזירים בזמן"]}
}
```

## `content` לפי `kind`
| `kind` | שדות |
|---|---|
| `title` | `subtitle`; `presenters`: השמות מ-`presenters` שב-brief, מופרדים בפסיקים. לא ממציאים שמות |
| `bullets` | `purpose`: `goals`, `explain` או `summary`; `bullets` |
| `mechanism` | `transition`: משפט מעבר, או `null` ברמה הראשונה; `bullets`; `api`: שורות Python של ה-API המרכזי |
| `code` | ראו בהמשך |
| `outcome` | `expected_result`, `limitation`, `use_case`, `developer_responsibility` |
| `table` | `columns`: הראשונה היא הימנית; `rows`: בכל שורה מספר תאים כמספר העמודות |
| `diagram` | `style`: `layers` (הפריט הראשון הוא השכבה התחתונה) או `flow` (שלבים לפי הסדר); `items`: רשימה של `label` ו-`detail` |
| `sources` | `entries`: מזהי כל המקורות שהמצגת מצטטת |

## שקופית `code`
| שדה | ערך |
|---|---|
| `takeaway` | המסר המרכזי, במשפט אחד |
| `code` | קוד הדוגמה |
| `depends_on` | מזהי שקופיות `code` קודמות שהקוד שלהן רץ לפני, או `[]` |
| `input` | שורות Python שמפעילות את הדוגמה ומדפיסות תוצאה |
| `expected_output` | הפלט |
| `output_kind` | `measured` או `illustration` |
| `code_origin` | `source`, `adaptation` או `new` |

התוכנית המלאה היא: הקוד של `depends_on`, אחריו `code`, ואחריו `input`. היא רצה בתיקייה שיש בה `catalog.json`.

```json
{
  "takeaway": "פונקציה רגילה מספיקה לחישוב קנס",
  "code": "def fine(days: int) -> int:\n    return days * 2",
  "depends_on": [],
  "input": "print(fine(3))",
  "expected_output": "6",
  "output_kind": "measured",
  "code_origin": "new"
}
```

## מה חייב להופיע
- השקופית הראשונה היא `title`.
- `bullets` עם `goals`, ו-`bullets` עם `summary`.
- `diagram` בסגנון `layers` עם ארבע שכבות.
- בכל רמה: `mechanism`, `code` ו-`outcome`, באותו `section`, והרמות לפי הסדר.
- `table` ב-`comparison` עם שורה לכל רמה.
- לפחות שקופית אחת ב-`process`, ושקופית `sources`.

## כללי טקסט
- טקסט רגיל: שורה אחת, בלי ירידת שורה.
- `api`, `code`, `input` ו-`expected_output`: מחרוזת אחת, עם `\n` בין השורות. לא רשימה של שורות.
- מונח כמו `TODO` או `{{topic}}` בתוך משפט: בגרשיים הפוכים, אחרת הוא נחשב טקסט זמני.
