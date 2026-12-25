callback({
 "vers": 0.01,
 "config": {
  "rate": "perhr",
  "valueColumns": [
   "linux",
   "mswin"
  ],
  "currencies": [
   "USD"
  ],
  "regions": [
   {
    "region": "us-east-1",
    "footnotes": {
     "*": "notAvailableForCCorCGPU"
    },
    "instanceTypes": [
     {
      "type": "generalCurrentGen",
      "sizes": [
       {
        "size": "a1.medium",
        "valueColumns": [
         {
          "name": "linux",
          "prices": {
           "USD": "0.0109"
          }
         },
         {
          "name": "mswin",
          "prices": {
           "USD": "N/A*"
          }
         }
        ]
       },
       {
        "size": "m5.large",
        "valueColumns": [
         {
          "name": "linux",
          "prices": {
           "USD": "0.0434"
          }
         },
         {
          "name": "mswin",
          "prices": {
           "USD": "0.1311"
          }
         }
        ]
       }
      ]
     }
    ]
   }
  ]
 }
});
