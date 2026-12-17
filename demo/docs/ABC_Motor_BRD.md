# ABC Insurance Motor Quote: Business Requirements

Client: ABC Insurance. Product: Motor.

## 1. Quote form

1. The user must sign in before getting a quote.
2. The driver age is required and must be between 18 and 80.
3. The vehicle value is required and must be between 1000 and 200000.
4. The cover type must be Comprehensive or Third Party.
5. The no claims discount (NCD) years must be between 0 and 9.
6. When a required field is empty, the system shall show an error message and shall not calculate a premium.

## 2. Premium calculation

1. The base premium is 3.5 percent of the vehicle value.
2. Third Party cover costs 60 percent of the Comprehensive base premium.
3. Drivers under 25 must pay a young driver loading of 25 percent.
4. Drivers aged 70 and over must pay a senior loading of 15 percent.
5. The NCD discount is 10 percent per year and must not exceed 50 percent.
6. The minimum premium is 300 before tax.
7. Tax of 12 percent shall be added to the premium after discounts and the minimum premium.
8. The total premium shall be rounded to 2 decimal places.

## 3. Rate table

| Cover type | Driver age band | Factor |
| --- | --- | --- |
| Comprehensive | 18-24 | 1.25 |
| Comprehensive | 25-69 | 1.00 |
| Comprehensive | 70-80 | 1.15 |
| Third Party | 18-24 | 0.75 |
| Third Party | 25-69 | 0.60 |
| Third Party | 70-80 | 0.69 |

## 4. Worked examples from the rate manual

These examples are the test oracle for premium calculation.

| Example | Driver age | Vehicle value | Cover type | No claims discount years | Expected total premium |
| --- | --- | --- | --- | --- | --- |
| 1 | 30 | 20000 | Comprehensive | 2 | 627.20 |
| 2 | 22 | 20000 | Comprehensive | 0 | 980.00 |
| 3 | 72 | 10000 | Third Party | 1 | 336.00 |
| 4 | 40 | 40000 | Comprehensive | 7 | 784.00 |
| 5 | 40 | 30000 | Comprehensive | 5 | 588.00 |
