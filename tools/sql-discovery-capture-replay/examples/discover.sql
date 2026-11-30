SELECT TOP (100) EnteredAt AS CandidateEnteredAt
FROM FictionalActivities
WHERE EnteredAt >= @StartDate AND EnteredAt < @EndDate
ORDER BY EnteredAt DESC;
