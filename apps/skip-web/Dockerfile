FROM node:22.18-slim

WORKDIR /app
COPY ./package*.json ./

RUN npm i
COPY . .

EXPOSE 5173

CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
