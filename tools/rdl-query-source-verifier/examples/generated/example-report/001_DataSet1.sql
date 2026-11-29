SELECT ItemName, ServiceLabel, ServiceEndedAt, StepEnteredAt,
       StepLabel, NoteText, CategoryName, RecordedBy
FROM ExampleOperations
WHERE StepEnteredAt BETWEEN @StartDate AND @EndDate
ORDER BY StepEnteredAt;
