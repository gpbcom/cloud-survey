/*
 * A trimmed capture of the former AWS EC2 price script (2014): one region, three sizes.
 */
callback({vers:0.01,config:{rate:"perhr",valueColumns:["vCPU","ECU","memoryGiB","storageGB","linux"],currencies:["USD"],regions:[{region:"us-east",instanceTypes:[{type:"generalCurrentGen",sizes:[{size:"m3.medium",vCPU:"1",ECU:"3",memoryGiB:"3.75",storageGB:"1 x 4 SSD",valueColumns:[{name:"linux",prices:{USD:"0.113"}}]},{size:"m3.large",vCPU:"2",ECU:"6.5",memoryGiB:"7.5",storageGB:"1 x 32 SSD",valueColumns:[{name:"linux",prices:{USD:"0.225"}}]}]},{type:"computeCurrentGen",sizes:[{size:"c3.large",vCPU:"2",ECU:"7",memoryGiB:"3.75",storageGB:"2 x 16 SSD",valueColumns:[{name:"linux",prices:{USD:"N/A*"}}]}]}]}]}});
