import "dotenv/config";
import { defineConfig, env } from "prisma/config";

export default defineConfig({
  schema: "prisma/schema.prisma",
  datasource: {
    // Prisma CLI/Migrate usa el Session pooler (5432), no el Transaction pooler de la API.
    // En Prisma 7 `directUrl` fue eliminado: esta es la única URL de conexión del CLI.
    url: env("DIRECT_URL"),
  },
});
