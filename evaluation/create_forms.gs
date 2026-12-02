/**
 * Creates the three Google Forms for the Nutrition Planner user study.
 *
 * How to run: go to https://script.google.com > New project, paste this file,
 * press CTRL+S and press Run. Approve the permission prompt (it only
 * creates forms in your Drive). The links are printed in the Execution log.
 *
 * Every question title starts with an item code ("U1. ...").
 * evaluation/analyze_questionnaires.py finds columns by these codes, so keep them
 * if you edit wording. System A = Nutrition Planner, System B = plain chat.
 */

const PAIR_CHOICES = [
  'A much more', 'A more', 'A slightly more', 'No difference',
  'B slightly more', 'B more', 'B much more',
];

function createAllForms() {
  const forms = {
    'Pre-session': createPreForm_(),
    'Post-task (fill in after EACH system)': createPostForm_(),
    'Pairwise (end of session)': createPairwiseForm_(),
  };
  Object.keys(forms).forEach(function (name) {
    Logger.log(name + '\n  fill in: ' + forms[name].getPublishedUrl() +
               '\n  edit:    ' + forms[name].getEditUrl());
  });
}

function idItem_(form) {
  form.addTextItem()
    .setTitle('ID. Participant ID')
    .setHelpText('Given by the researcher, for example P01. Use the same ID in every form.')
    .setRequired(true);
}

function createPreForm_() {
  const f = FormApp.create('Nutrition Planner study: pre-session questionnaire');
  f.setDescription('About 5 minutes. There are no right or wrong answers.');
  idItem_(f);
  f.addCheckboxItem()
    .setTitle('C1. Consent')
    .setHelpText('I have read the consent form. I agree to take part and to have my answers and chat logs used, without my name, for this course study.')
    .setChoiceValues(['I agree'])
    .setRequired(true);
  f.addMultipleChoiceItem()
    .setTitle('P1. What is your age range?')
    .setChoiceValues(['18–24', '25–34', '35–44', '45+'])
    .setRequired(true);
  f.addListItem()
    .setTitle('P2. On how many days a week do you cook a main meal at home?')
    .setChoiceValues(['0', '1', '2', '3', '4', '5', '6', '7'])
    .setRequired(true);
  f.addMultipleChoiceItem()
    .setTitle('P3. How do you usually decide what to cook?')
    .setChoiceValues(['On the day', 'A few days ahead', 'With a weekly plan', 'Someone else decides'])
    .setRequired(true);
  f.addMultipleChoiceItem()
    .setTitle('P4. How often do you use AI chat assistants such as ChatGPT?')
    .setChoiceValues(['Never', 'Monthly', 'Weekly', 'Daily'])
    .setRequired(true);
  f.addMultipleChoiceItem()
    .setTitle('P5. Does anyone you cook for have a food allergy or dietary rule?')
    .setChoiceValues(['No', 'Yes'])
    .setRequired(true);
  f.addTextItem()
    .setTitle('P5b. If yes, which? (a few words)');
  f.addScaleItem()
    .setTitle('P6. How much do you expect an AI assistant to help you plan meals?')
    .setBounds(1, 7)
    .setLabels('Not at all', 'A great deal')
    .setRequired(true);
  f.addGridItem()
    .setTitle('P7. Rank from most to least important when planning meals')
    .setHelpText('Use each rank once.')
    .setRows(['Taste', 'Cost', 'Cooking time', 'Nutrition', 'Variety'])
    .setColumns(['1st', '2nd', '3rd', '4th', '5th'])
    .setValidation(FormApp.createGridValidation()
      .setHelpText('Use each rank once.')
      .requireLimitOneResponsePerColumn()
      .build())
    .setRequired(true);
  return f;
}

function createPostForm_() {
  const f = FormApp.create('Nutrition Planner study: after each system');
  f.setDescription('Fill this in right after each task, about the system you just used.');
  idItem_(f);
  f.addMultipleChoiceItem()
    .setTitle('S. Which system did you just use?')
    .setChoiceValues(['A', 'B'])
    .setRequired(true);
  f.addMultipleChoiceItem()
    .setTitle('K. Which task was this?')
    .setChoiceValues(['Task 1', 'Task 2'])
    .setRequired(true);

  f.addSectionHeaderItem().setTitle('How much do you agree?');
  [
    ['U1', 'This system’s capabilities meet my requirements.'],
    ['U2', 'Using this system is a frustrating experience.'],
    ['U3', 'This system is easy to use.'],
    ['U4', 'I have to spend too much time correcting things with this system.'],
  ].forEach(function (item) {
    f.addScaleItem()
      .setTitle(item[0] + '. ' + item[1])
      .setBounds(1, 7)
      .setLabels('Strongly disagree', 'Strongly agree')
      .setRequired(true);
  });

  f.addSectionHeaderItem()
    .setTitle('About the task you just did')
    .setHelpText('Choose a number from 0 to 100.');
  const steps = [];
  for (let v = 0; v <= 100; v += 5) steps.push(String(v));
  [
    ['T1', 'Mental demand: How mentally demanding was the task?', '0 = very low, 100 = very high'],
    ['T2', 'Physical demand: How physically demanding was the task?', '0 = very low, 100 = very high'],
    ['T3', 'Temporal demand: How hurried or rushed did you feel?', '0 = very low, 100 = very high'],
    ['T4', 'Performance: How successful were you in accomplishing the task?', '0 = perfect, 100 = failure'],
    ['T5', 'Effort: How hard did you have to work?', '0 = very low, 100 = very high'],
    ['T6', 'Frustration: How insecure, discouraged, irritated, stressed or annoyed were you?', '0 = very low, 100 = very high'],
  ].forEach(function (item) {
    f.addListItem()
      .setTitle(item[0] + '. ' + item[1])
      .setHelpText(item[2])
      .setChoiceValues(steps)
      .setRequired(true);
  });
  return f;
}

function createPairwiseForm_() {
  const f = FormApp.create('Nutrition Planner study: comparing A and B');
  f.setDescription('For each question, choose how much more it applies to System A or to System B.');
  idItem_(f);
  [
    ['O1', 'With which system did you end up with a meal plan you would actually cook?'],
    ['O2', 'Which system’s final plan better respected the constraints you gave?'],
    ['O3', 'Which system’s nutrition and cost figures did you trust more?'],
    ['O4', 'Which system left you less satisfied with the final plan?'],
    ['I1', 'Which system took your corrections into account more effectively?'],
    ['I2', 'Which system gave you more control over which meals went into the plan?'],
    ['I3', 'Which system’s proposals better reflected what matters most to you?'],
    ['I4', 'With which system was it easier to spot a problem in a proposed meal?'],
  ].forEach(function (item) {
    f.addMultipleChoiceItem()
      .setTitle(item[0] + '. ' + item[1])
      .setChoiceValues(PAIR_CHOICES)
      .setRequired(true);
  });
  f.addParagraphTextItem().setTitle('Q1. What did you change or add that made the plan better?');
  f.addParagraphTextItem().setTitle('Q2. What, if anything, was confusing or frustrating, and in which system?');
  return f;
}
