import "dotenv/config";
import { PrismaPg } from "@prisma/adapter-pg";
import { PrismaClient } from "../generated/prisma/client";

// Prisma 7 exige un driver adapter: `new PrismaClient()` sin `adapter` ya no es válido.
// La API Python no usa este cliente; se incluye para herramientas Node / uso futuro.
const adapter = new PrismaPg({ connectionString: process.env.DATABASE_URL! });

export const prisma = new PrismaClient({ adapter });
