SELECT ItemName, ServiceName, ServiceEndTime, EnteredAt, StepName, Notes, ProductName, CreatedBy
FROM FictionalActivities
WHERE EnteredAt >= @StartDate AND EnteredAt <= @EndDate
ORDER BY EnteredAt;
