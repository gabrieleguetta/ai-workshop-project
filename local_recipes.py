"""Original two-serving recipes. All active and total times are kitchen estimates."""

from typing import Literal, NamedTuple, Optional

from food_tools import _key, diet_tags, resolve
from models import Ingredient, Recipe, Source


class _Dish(NamedTuple):
    english: str
    hebrew: str
    active: int
    total: int
    grams: dict[str, int]
    steps: list[tuple[str, str]]
    aliases: tuple[str, ...] = ()


_CHICKEN = {"Chicken Breast": 300, "Olive Oil": 10, "Paprika": 2, "Salt": 2}
_SEAR = (
    "Slice the chicken, season with paprika and salt, and sauté in oil to 74°C at the center.",
    "פורסים את חזה העוף, מתבלים בפפריקה ובמלח ומטגנים בשמן עד ל־74 מעלות במרכז הנתח.",
)
_BALLS = {"Turkey Mince": 320, "Onion": 60, "Parsley": 10, "Cumin": 2, "Salt": 2}
_BAKE = [
    (
        "Mix turkey with grated onion, chopped parsley, cumin and salt. Roll into small balls.",
        "מערבבים הודו טחון עם בצל מגורר, פטרוזיליה קצוצה, כמון ומלח ומגלגלים לקציצות קטנות.",
    ),
    (
        "Bake on a lined tray at 200°C until the centers reach 74°C.",
        "אופים על נייר אפייה בחום של 200 מעלות עד שהקציצות מגיעות ל־74 מעלות במרכז.",
    ),
]
_MASH = {"Potatoes": 500, "Olive Oil": 20, "Water": 80}
_MASH_STEPS = [
    (
        "Peel and cube the potatoes. Steam until a fork slides through.",
        "קולפים את תפוחי האדמה, חותכים לקוביות ומאדים עד שמזלג חודר בקלות.",
    ),
    (
        "Mash while hot with olive oil, salt and the warm water.",
        "מועכים כשהקוביות עדיין חמות עם שמן זית, מלח ומים חמימים.",
    ),
]

_DISHES = {
    "local:chicken-couscous": _Dish(
        "Chicken couscous",
        "קוסקוס ועוף",
        15,
        25,
        {**_CHICKEN, "Couscous": 140, "Water": 175, "Carrot": 100, "Cumin": 2},
        [
            (
                "Pour boiling water over instant couscous. Cover for 5 minutes and fluff.",
                "יוצקים מים רותחים על קוסקוס מהיר הכנה, מכסים ל־5 דקות ומאווררים במזלג.",
            ),
            _SEAR,
            (
                "Stir grated carrot and cumin into the pan for 2 minutes. Fold in the couscous.",
                "מוסיפים למחבת גזר מגורר וכמון, מערבבים שתי דקות ומקפלים פנימה את הקוסקוס.",
            ),
        ],
        ("Chicken with couscous", "Chicken and couscous", "קוסקוס עם עוף", "עוף עם קוסקוס"),
    ),
    "local:beef-noodles": _Dish(
        "Beef stir-fry with noodles",
        "מוקפץ בקר עם נודלס",
        20,
        25,
        {
            "Beef": 260,
            "Egg Noodles": 140,
            "Red Pepper": 150,
            "Ginger": 8,
            "Vegetable Oil": 12,
            "Soy Sauce": 22,
        },
        [
            (
                "Boil the noodles until just tender and drain. Slice the pepper and beef thinly.",
                "מבשלים את הנודלס עד לריכוך קל ומסננים. פורסים את הפלפל והבקר לרצועות דקות.",
            ),
            (
                "Stir-fry the beef in hot oil until cooked through. Add pepper and grated ginger.",
                "מקפיצים את הבקר בשמן חם עד שהוא עשוי היטב. מוסיפים פלפל וג׳ינג׳ר מגורר.",
            ),
            (
                "When the pepper starts to soften, toss in the noodles and soy sauce.",
                "כשהפלפל מתחיל להתרכך מוסיפים את הנודלס ורוטב הסויה ומערבבים.",
            ),
        ],
        (
            "Beef stir fry with noodles",
            "Beef noodle stir-fry",
            "מוקפץ בקר ונודלס",
            "מוקפץ עם בקר ונודלס",
        ),
    ),
    "local:chicken-pita-tahini": _Dish(
        "Chicken breast pita with tahini",
        "פיתה עם חזה עוף וטחינה",
        18,
        20,
        {
            **_CHICKEN,
            "Pita Bread": 120,
            "Tahini": 40,
            "Water": 35,
            "Lemon Juice": 12,
            "Cucumber": 100,
        },
        [
            (
                "Whisk tahini with lemon juice and cold water. Dice the cucumber.",
                "טורפים טחינה גולמית עם מיץ לימון ומים קרים. חותכים את המלפפון לקוביות.",
            ),
            _SEAR,
            (
                "Warm the pitas, split them open and fill with chicken, cucumber and tahini.",
                "מחממים את הפיתות, פותחים כיס בכל פיתה וממלאים בעוף, במלפפון ובטחינה.",
            ),
        ],
        ("Pita with chicken breast and tahini", "פיתה עם חזה עוף עם טחינה"),
    ),
    "local:chicken-breast": _Dish(
        "Chicken breast",
        "חזה עוף",
        12,
        15,
        {**_CHICKEN, "Lemon Juice": 15},
        [
            _SEAR,
            (
                "Take off the heat and spoon lemon juice over the slices.",
                "מסירים מהאש ומזלפים מיץ לימון על פרוסות העוף.",
            ),
        ],
    ),
    "local:turkey-meatballs-mash": _Dish(
        "Turkey meatballs with mashed potatoes",
        "קציצות הודו עם פירה",
        20,
        40,
        {**_BALLS, **_MASH, "Salt": 5},
        [
            (
                "Use half the salt for the meatballs and half for the mash.",
                "מחלקים את המלח שווה בשווה בין הקציצות לפירה.",
            ),
            *_BAKE,
            *_MASH_STEPS,
            ("Nestle the meatballs in the warm mash.", "מניחים את הקציצות על הפירה החם."),
        ],
        ("Turkey meatballs and mashed potatoes", "קציצות הודו ופירה"),
    ),
    "local:turkey-meatballs": _Dish("Turkey meatballs", "קציצות הודו", 12, 30, _BALLS, _BAKE),
    "local:mashed-potatoes": _Dish(
        "Mashed potatoes",
        "פירה",
        10,
        25,
        {**_MASH, "Salt": 3},
        _MASH_STEPS,
        ("פירה תפוחי אדמה",),
    ),
    "local:tahini": _Dish(
        "Tahini",
        "טחינה",
        5,
        5,
        {"Tahini": 60, "Lemon Juice": 18, "Water": 55, "Garlic": 3, "Salt": 1},
        [
            (
                "Crush garlic with salt and stir into tahini paste with lemon juice.",
                "כותשים שום עם מלח ומערבבים עם טחינה גולמית ומיץ לימון.",
            ),
            (
                "Whisk in cold water a little at a time until smooth.",
                "מוסיפים מים קרים בהדרגה וטורפים עד שמתקבל מרקם חלק.",
            ),
        ],
        ("Tahini sauce",),
    ),
    "local:noodles": _Dish(
        "Noodles",
        "נודלס",
        6,
        12,
        {"Egg Noodles": 140, "Sesame Oil": 8, "Spring Onions": 25},
        [
            (
                "Boil the noodles until tender and drain well.",
                "מבשלים את הנודלס במים רותחים עד לריכוך ומסננים היטב.",
            ),
            (
                "Toss with sesame oil and thinly sliced spring onions.",
                "מערבבים עם שמן שומשום ובצל ירוק פרוס דק.",
            ),
        ],
    ),
    "local:pita": _Dish(
        "Pita",
        "פיתה",
        15,
        85,
        {"Bread Flour": 150, "Water": 95, "Instant Yeast": 3, "Salt": 3},
        [
            (
                "Knead flour, yeast, salt and lukewarm water into a smooth dough.",
                "לשים קמח, שמרים, מלח ומים פושרים עד לקבלת בצק חלק.",
            ),
            (
                "Cover until doubled. Heat a baking tray in a 250°C oven.",
                "מכסים עד שהבצק מכפיל את נפחו. מחממים תבנית בתנור בחום של 250 מעלות.",
            ),
            (
                "Roll into thin rounds and bake on the hot tray until puffed and lightly browned.",
                "מרדדים לעיגולים דקים ואופים על התבנית החמה עד שהפיתות מתנפחות ומזהיבות מעט.",
            ),
        ],
        ("Pita bread",),
    ),
    "local:vegetable-soup": _Dish(
        "Vegetable soup",
        "מרק ירקות",
        12,
        35,
        {
            "Onion": 80,
            "Carrot": 120,
            "Zucchini": 150,
            "Potatoes": 180,
            "Olive Oil": 10,
            "Water": 650,
            "Salt": 4,
            "Parsley": 8,
        },
        [
            (
                "Dice the vegetables. Soften the onion and carrot in olive oil.",
                "חותכים את הירקות לקוביות. מרככים את הבצל והגזר בשמן זית.",
            ),
            (
                "Add zucchini, potatoes, water and salt. Simmer until the potatoes soften.",
                "מוסיפים קישוא, תפוחי אדמה, מים ומלח ומבשלים בבעבוע עדין עד שתפוחי האדמה רכים.",
            ),
            (
                "Mash a few cubes in the pot and stir in chopped parsley.",
                "מועכים כמה קוביות בסיר ומערבבים פנימה פטרוזיליה קצוצה.",
            ),
        ],
    ),
    "local:lentil-soup": _Dish(
        "Lentil soup",
        "מרק עדשים",
        10,
        30,
        {
            "Red Lentils": 140,
            "Carrot": 100,
            "Garlic": 5,
            "Olive Oil": 10,
            "Cumin": 2,
            "Water": 750,
            "Salt": 4,
            "Lemon Juice": 15,
        },
        [
            (
                "Soften grated carrot and minced garlic in oil. Stir in cumin.",
                "מרככים גזר מגורר ושום כתוש בשמן ומערבבים פנימה כמון.",
            ),
            (
                "Add rinsed lentils, water and salt. Simmer until the lentils break down.",
                "מוסיפים עדשים שטופות, מים ומלח ומבשלים על אש נמוכה עד שהעדשים מתפרקות.",
            ),
            (
                "Whisk briefly to thicken and finish with lemon juice.",
                "טורפים מעט להסמכה ומוסיפים מיץ לימון בסוף הבישול.",
            ),
        ],
    ),
    "local:shakshuka": _Dish(
        "Shakshuka",
        "שקשוקה",
        12,
        30,
        {
            "Eggs": 200,
            "Tomato": 450,
            "Red Pepper": 120,
            "Garlic": 6,
            "Olive Oil": 12,
            "Paprika": 3,
            "Salt": 3,
        },
        [
            (
                "Soften diced pepper and garlic in oil. Stir in paprika.",
                "מרככים קוביות פלפל ושום קצוץ בשמן ומוסיפים פפריקה.",
            ),
            (
                "Add grated tomatoes and salt. Simmer until a spoon leaves a trail.",
                "מוסיפים עגבניות מגוררות ומלח ומבשלים עד שכף משאירה שביל ברוטב.",
            ),
            (
                "Slip eggs into wells in the sauce. Cover and cook until whites and yolks set.",
                "יוצרים גומות ברוטב ושוברים לתוכן את הביצים. מכסים ומבשלים עד שהחלבונים והחלמונים מתייצבים.",
            ),
        ],
    ),
    "local:whole-wheat-bread": _Dish(
        "Whole wheat bread",
        "לחם מלא",
        15,
        115,
        {"Wholemeal Flour": 160, "Water": 120, "Instant Yeast": 3, "Salt": 3, "Olive Oil": 6},
        [
            (
                "Knead flour, yeast, salt, warm water and oil into a soft dough.",
                "לשים קמח מלא, שמרים, מלח, מים פושרים ושמן לבצק רך.",
            ),
            (
                "Cover until doubled. Shape a small loaf and let rise again until puffy.",
                "מכסים עד להכפלת הנפח. מעצבים כיכר קטנה ומתפיחים שוב עד שהיא תפוחה.",
            ),
            (
                "Bake at 200°C for about 25 minutes until browned. Cool before slicing.",
                "אופים בחום של 200 מעלות כ־25 דקות עד להשחמה. מצננים לפני הפריסה.",
            ),
        ],
        ("Wholemeal bread", "Wholegrain bread", "Whole grain bread"),
    ),
    "local:vegetable-salad": _Dish(
        "Vegetable salad",
        "סלט ירקות",
        8,
        8,
        {
            "Tomato": 200,
            "Cucumber": 180,
            "Parsley": 10,
            "Lemon Juice": 15,
            "Olive Oil": 10,
            "Salt": 2,
        },
        [
            (
                "Dice the tomatoes and cucumber finely. Chop the parsley.",
                "חותכים עגבניות ומלפפון לקוביות קטנות וקוצצים את הפטרוזיליה.",
            ),
            (
                "Whisk lemon juice, oil and salt. Toss with the vegetables just before serving.",
                "טורפים מיץ לימון, שמן ומלח ומערבבים עם הירקות ממש לפני ההגשה.",
            ),
        ],
    ),
}

# Unspecified meat (פיתה עם בשר כלשהו עם טחינה) needs clarification by the caller.
_INDEX = {
    alias.casefold(): recipe_id
    for recipe_id, dish in _DISHES.items()
    for alias in (dish.english, dish.hebrew, *dish.aliases)
}
_AS_SUPPLIED = {"Pita Bread", "Tahini", "Soy Sauce"}


def _ingredient(name: str, grams: int) -> Ingredient:
    food = resolve(name)
    basis: Literal["as_supplied", "raw"] = "as_supplied" if name in _AS_SUPPLIED else "raw"
    return Ingredient(
        name=name,
        ingredient_id=f"food:{_key(food['name'])}" if food else None,
        quantity=grams,
        unit="g",
        grams=grams,
        basis=basis if food else "unknown",
        allergens=food["tags"] if food else [],
    )


def local_names() -> dict[str, str]:
    return {dish.english: dish.hebrew for dish in _DISHES.values()}


def local_recipe(name: str) -> Optional[Recipe]:
    recipe_id = _INDEX.get(name.casefold())
    if recipe_id is None:
        return None
    dish = _DISHES[recipe_id]
    ingredients = [_ingredient(food, grams) for food, grams in dish.grams.items()]
    known = all(i.ingredient_id for i in ingredients)
    tags = {tag for i in ingredients for tag in i.allergens}
    return Recipe(
        id=recipe_id,
        name=dish.english,
        servings=2,
        ingredients=ingredients,
        ingredients_complete=True,
        instructions=[en for en, _ in dish.steps],
        source=Source(name="Planner kitchen", reference="Estimated times for two servings"),
        active_minutes=dish.active,
        total_minutes=dish.total,
        timing_servings=2,
        allergens_complete=known,
        dietary_tags=diet_tags(tags) if known else [],
        dietary_tags_complete=known,
    )


def hebrew_instructions(recipe_id: str) -> list[str]:
    dish = _DISHES.get(recipe_id)
    return [he for _, he in dish.steps] if dish else []
