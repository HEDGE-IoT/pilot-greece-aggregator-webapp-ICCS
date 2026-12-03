# Reusable React dashboard

This is the repository for a reusable React dashboard.  
When run, two components are deployed: 
- A React application
- An NGINX Proxy Manager instance

## Deployment Instructions
### Step 1: _Move inside the folder_

```cd \react-dash```

### Step 2: _Run the docker-compose.yml file to create and begin the containers_
**Add an external network and place all the containers in this network before runing the docker-compose.yml**.

``` docker compose up -d --build```

Now, the **React application** will run on http://your-domain:3000, while **NGINX Procy Manager** will run on http://your-domain:81.

### Step 3: _NGINX Proxy Managet initialization_
Open the NGINX Proxy Manager on http://your-domain:81.  
Follow the instructions [here](https://nginxproxymanager.com/guide/#quick-setup) (step 4 and below) to initialize your account.

### Step 4: _Acquire SSL Certificate_
Navigate to **_SSL Certificates_** >> **_Let's Encrypt_** and create a certificate a new certificate for your subdomain, like in the following image:  
![img.png](img.png)

### Step 5
Navigate to **_Hosts_** >> **_Proxy Hosts_** and add a new one.
- **Domain names**: Your subdomain (e.g. application-name.your-domain) for the React application.
- **Forward Hostname / IP**: The name of the React application container (**react-dashboard**, as specified in the docker-compose.yml)
- **Forward Port**: 3000 (default exported port by React)

The image below, show the other options that should be entered.   
![img_1.png](img_1.png)

In the SSL Certificate field, choose the certificate you created above (below an example, existing certificate is selected).  
![img_2.png](img_2.png)

### The end
🎉 The React dashboard runs in https://application-name.your-domain!

## Keycloak integration instructions
All the needed configuration is documented in `src/Keycloak.js`.
_________________

**To be added**
- Screenshots of correct client configuration in Keycloak.

**Notes**
- CSS is based in [MUI](https://mui.com/).
- In `src/index.css` the classes are separated by component with specific comments in between.
- For any clarifications, contact [gkorbakis@epu.ntua.gr](gkorbakis@epu.ntua.gr)